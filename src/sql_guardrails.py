"""
SQL guardrails: ensure LLM-generated SQL is a single, read-only SELECT / CTE query.

Validation is layered:
1. Parse with ``sqlparse`` and reject anything that is not exactly one statement.
2. Require the statement type to be ``SELECT`` (sqlparse resolves ``WITH ... SELECT``
   CTEs to ``SELECT``; ``WITH ... DELETE`` resolves to ``DELETE`` and is rejected).
3. Scan every token for write / DDL / admin keywords (INSERT, DROP, PRAGMA, ATTACH, ...)
   so they cannot hide inside a CTE or sub-query. String literals and comments are ignored.

The database connection is additionally opened read-only (see ``graph.execute_sql``)
as defence in depth.
"""

from __future__ import annotations

import sqlparse
from sqlparse import tokens as T

# Keywords that must never appear outside string literals / comments.
FORBIDDEN_KEYWORDS = frozenset(
    {
        "INSERT", "UPDATE", "DELETE", "MERGE", "UPSERT", "REPLACE",
        "CREATE", "ALTER", "DROP", "TRUNCATE", "RENAME",
        "GRANT", "REVOKE",
        "ATTACH", "DETACH", "PRAGMA", "VACUUM", "REINDEX",
        "BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE",
        "EXEC", "EXECUTE", "CALL", "LOAD_EXTENSION",
    }
)

_KEYWORD_TTYPES = (T.Keyword, T.Keyword.DML, T.Keyword.DDL, T.Keyword.DCL)


class SQLGuardrailError(ValueError):
    """Raised when a query violates the read-only, single-statement policy."""


def _strip_code_fences(sql: str) -> str:
    return sql.replace("```sql", "").replace("```", "").strip()


def validate_sql(sql: str) -> str:
    """
    Validate ``sql`` and return a cleaned, executable version (no trailing semicolon,
    no comments).

    Raises:
        SQLGuardrailError: if the query is empty, contains multiple statements,
            is not a SELECT/CTE, or contains a forbidden keyword.
    """
    if sql is None or not str(sql).strip():
        raise SQLGuardrailError("Empty SQL query.")

    cleaned = sqlparse.format(_strip_code_fences(str(sql)), strip_comments=True).strip()
    statements = [s for s in sqlparse.parse(cleaned) if s.value.strip().strip(";").strip()]

    if not statements:
        raise SQLGuardrailError("Empty SQL query.")
    if len(statements) > 1:
        raise SQLGuardrailError(
            f"Only a single SQL statement is allowed (found {len(statements)})."
        )

    statement = statements[0]

    for token in statement.flatten():
        if token.ttype in _KEYWORD_TTYPES or any(token.ttype in t for t in _KEYWORD_TTYPES):
            word = token.normalized.upper()
            if word in FORBIDDEN_KEYWORDS:
                raise SQLGuardrailError(f"Forbidden keyword in query: {word}.")
        elif token.ttype in T.Name and token.value.upper() == "LOAD_EXTENSION":
            raise SQLGuardrailError("Forbidden function in query: LOAD_EXTENSION.")

    stmt_type = statement.get_type()
    if stmt_type != "SELECT":
        raise SQLGuardrailError(
            f"Only read-only SELECT / WITH queries are allowed (got {stmt_type})."
        )

    return statement.value.strip().rstrip(";").strip()


def is_safe_sql(sql: str) -> bool:
    """Boolean convenience wrapper around :func:`validate_sql`."""
    try:
        validate_sql(sql)
        return True
    except SQLGuardrailError:
        return False
