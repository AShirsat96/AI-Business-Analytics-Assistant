import pytest

from src.sql_guardrails import SQLGuardrailError, is_safe_sql, validate_sql


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM vessels",
        "select vessel_name from vessels limit 10;",
        "SELECT v.vessel_name, COUNT(*) FROM vessels v JOIN voyage_legs l "
        "ON v.vessel_id = l.vessel_id GROUP BY v.vessel_name",
        "WITH t AS (SELECT vessel_id, SUM(quantity_mt) q FROM bunker_deliveries "
        "GROUP BY vessel_id) SELECT * FROM t ORDER BY q DESC",
        "SELECT * FROM (SELECT vessel_id FROM vessels) sub",
        "SELECT 'DROP TABLE vessels' AS harmless_literal",
        "-- leading comment\nSELECT 1",
        "SELECT vessel_name FROM vessels /* DELETE */",
        "SELECT REPLACE(vessel_name, 'MV ', '') FROM vessels",
        "```sql\nSELECT 1\n```",
    ],
)
def test_allows_read_only_queries(sql):
    assert is_safe_sql(sql)
    cleaned = validate_sql(sql)
    assert not cleaned.endswith(";")
    assert "```" not in cleaned


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO vessels VALUES (1, 'x')",
        "UPDATE vessels SET flag = 'X'",
        "DELETE FROM vessels",
        "DROP TABLE vessels",
        "CREATE TABLE t (id INT)",
        "ALTER TABLE vessels ADD COLUMN x INT",
        "PRAGMA table_info(vessels)",
        "ATTACH DATABASE 'other.db' AS other",
        "VACUUM",
        "REPLACE INTO vessels VALUES (1, 'x')",
        "WITH t AS (SELECT 1) DELETE FROM vessels",
        "WITH t AS (SELECT 1) INSERT INTO vessels SELECT * FROM t",
        "SELECT load_extension('evil.so')",
    ],
)
def test_rejects_write_and_admin_queries(sql):
    assert not is_safe_sql(sql)
    with pytest.raises(SQLGuardrailError):
        validate_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1; SELECT 2",
        "SELECT * FROM vessels; DROP TABLE vessels",
        "SELECT 1;\n\nDELETE FROM vessels;",
    ],
)
def test_rejects_multiple_statements(sql):
    with pytest.raises(SQLGuardrailError, match="single|Forbidden"):
        validate_sql(sql)


@pytest.mark.parametrize("sql", ["", "   ", ";", "-- only a comment", None])
def test_rejects_empty(sql):
    with pytest.raises(SQLGuardrailError):
        validate_sql(sql)


def test_trailing_semicolon_single_statement_ok():
    assert validate_sql("SELECT 1;;") == "SELECT 1"
