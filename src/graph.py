"""
LangGraph Text-to-SQL workflow: guardrails -> SQL generation -> guarded execution
-> self-healing retries -> analysis -> optional Plotly visualization.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from typing import AsyncIterator, TypedDict

from langgraph.graph import END, StateGraph

from src.config import (
    AGENT_CONFIGS,
    DB_PATH,
    MAX_RESULT_ROWS,
    MAX_SQL_RETRIES,
    PROFILE,
    QUERY_TIMEOUT_SECONDS,
    RECURSION_LIMIT,
)
from src.llm import chat
from src.sql_guardrails import SQLGuardrailError, validate_sql
from src.visualizer import decide_graph_need, viz_agent


class AgentState(TypedDict):
    """State of the agent workflow"""
    question: str
    sql_query: str
    query_result: str
    final_answer: str
    error: str
    iteration: int
    needs_graph: bool
    graph_type: str
    graph_json: str  # Plotly figure JSON for Chainlit
    is_in_scope: bool  # Whether the question is about the domain data


def _system_prompt(agent: str) -> str:
    return AGENT_CONFIGS[agent]["system_prompt"].format(domain_label=PROFILE.label)


def _strip_fences(text: str) -> str:
    return text.replace("```sql", "").replace("```", "").strip()


# --------------------------------------------------------------------------- #
# Database
# --------------------------------------------------------------------------- #
class QueryTimeoutError(Exception):
    pass


def get_readonly_connection() -> sqlite3.Connection:
    """Open the SQLite DB in read-only mode (defence in depth behind sql_guardrails)."""
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Database not found at {DB_PATH}. Run `python data/build_sample_db.py` "
            "(fleet) or `python data/build_olist_db.py` (ecommerce)."
        )
    return sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True, check_same_thread=False)


def execute_with_timeout(conn, query, timeout_seconds=QUERY_TIMEOUT_SECONDS):
    """Run a query in a worker thread; interrupt it if it exceeds the timeout."""
    result_container = [None, None, None]  # [data, columns, error]

    def run_query():
        try:
            cursor = conn.cursor()
            cursor.execute(query)
            result_container[0] = cursor.fetchall()
            result_container[1] = [d[0] for d in cursor.description] if cursor.description else []
        except Exception as e:
            result_container[2] = str(e)

    thread = threading.Thread(target=run_query)
    thread.start()
    thread.join(timeout=timeout_seconds)

    if thread.is_alive():
        try:
            conn.interrupt()
        except Exception:
            pass
        thread.join(timeout=2)
        raise QueryTimeoutError(f"Query exceeded {timeout_seconds}s timeout.")

    if result_container[2]:
        raise Exception(result_container[2])

    return result_container[0], result_container[1]


# --------------------------------------------------------------------------- #
# Agents
# --------------------------------------------------------------------------- #
def guardrails_agent(state: AgentState) -> AgentState:
    """Check if the question is within scope"""
    question = state["question"]
    topics = "\n".join(f"- {t}" for t in PROFILE.scope_topics)
    examples = "\n".join(f'- "{q}"' for q in PROFILE.in_scope_examples)

    prompt = f"""You are a guardrails system for a {PROFILE.label} database chatbot. Your job is to determine if a user's question is related to {PROFILE.label} data, if it's a greeting, or if it's out of scope.

The chatbot has access to a {PROFILE.label} database with information about:
{topics}

Examples of GREETING messages:
- "Hi", "Hello", "Hey"
- "Good morning", "Good afternoon"
- "How are you?"
- Any casual greeting or introduction

Examples of IN-SCOPE questions:
{examples}

Examples of OUT-OF-SCOPE questions:
- Personal questions (e.g., "What is my wife's name?", "Where do I live?")
- Political questions (e.g., "Who should I vote for?", "What do you think about the president?")
- General knowledge (e.g., "What is the capital of France?", "How does photosynthesis work?")
- Unrelated topics (e.g., "Tell me a joke", "What's the weather like?")
- Requests to modify, delete or insert data

User Question: {question}

Analyze the question and respond in JSON format:
{{
    "is_in_scope": true/false,
    "is_greeting": true/false,
    "reason": "brief explanation of why it is or isn't in scope or if it's a greeting"
}}

If the question is a greeting, mark is_greeting as true and is_in_scope as false.
If the question is ambiguous but could potentially relate to the {PROFILE.label} data, mark it as in_scope."""

    result = json.loads(chat(_system_prompt("guardrails_agent"), prompt, temperature=0, json_mode=True))
    state["is_in_scope"] = result.get("is_in_scope", False)

    if result.get("is_greeting", False):
        state["final_answer"] = PROFILE.greeting
        return state

    if not state["is_in_scope"]:
        state["final_answer"] = PROFILE.out_of_scope_message

    return state


def sql_agent(state: AgentState) -> AgentState:
    """Generate SQL query from natural language question"""
    question = state["question"]
    iteration = state.get("iteration", 0)
    previous_error = state.get("error", "")

    q_lower = question.lower()
    specific_hints = "".join(
        hint for keywords, hint in PROFILE.sql_hints if any(kw in q_lower for kw in keywords)
    )

    error_context = ""
    if previous_error:
        error_context = f"\nPREVIOUS ATTEMPT FAILED WITH ERROR: {previous_error}\nPlease fix this issue.\n"

    prompt = f"""You are a SQL expert. Convert the following natural language question into a valid SQLite query.

{PROFILE.schema_info}
{specific_hints}
{error_context}

Question: {question}

Important Guidelines:
1. Use only the tables and columns mentioned in the schema
2. Use proper JOIN clauses when querying multiple tables
3. Return ONLY the SQL query without any explanation or markdown formatting
4. Return exactly ONE read-only SELECT statement. If the question has multiple sub-questions, combine them with CTEs (WITH ...), sub-queries or UNION ALL - never multiple statements
5. Use aggregate functions (COUNT, SUM, AVG, etc.) appropriately
6. Add LIMIT clauses for queries that might return many rows (default LIMIT 10 unless user specifies)
7. Use proper WHERE clauses to filter data
8. For date comparisons, use SQLite functions: DATE(), JULIANDAY(), STRFTIME()
9. Never use INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, PRAGMA or ATTACH

Generate the SQL query:"""

    state["sql_query"] = _strip_fences(chat(_system_prompt("sql_agent"), prompt, temperature=0))
    state["iteration"] = iteration + 1
    return state


def execute_sql(state: AgentState) -> AgentState:
    """Validate (read-only, single statement) and execute the generated SQL query"""
    try:
        safe_sql = validate_sql(state["sql_query"])
        conn = get_readonly_connection()
        try:
            rows, columns = execute_with_timeout(conn, safe_sql)
        finally:
            conn.close()

        results = [dict(zip(columns, row)) for row in rows[:MAX_RESULT_ROWS]]
        state["query_result"] = json.dumps(results, indent=2, default=str) if results else "No results found."
        state["error"] = ""

    except SQLGuardrailError as e:
        state["error"] = f"SQL Guardrail Violation: {e}"
        state["query_result"] = ""
    except Exception as e:
        state["error"] = f"SQL Execution Error: {e}"
        state["query_result"] = ""

    return state


def error_agent(state: AgentState) -> AgentState:
    """Handle errors and attempt to fix the SQL query"""
    error = state["error"]
    sql_query = state["sql_query"]
    question = state["question"]
    iteration = state.get("iteration", 0)

    if iteration > MAX_SQL_RETRIES:
        state["final_answer"] = f"I apologize, but I'm having trouble generating a correct SQL query for your question. Error: {error}"
        return state

    error_lower = error.lower()
    error_hints = ""
    if "no such column" in error_lower:
        error_hints = PROFILE.column_error_hints
    elif "no such function" in error_lower:
        error_hints = """
FUNCTION ERROR - SQLite doesn't have these functions:
- Use JULIANDAY(date2) - JULIANDAY(date1) instead of DATEDIFF
- Use STRFTIME('%Y', date) instead of YEAR(date)
- Use STRFTIME('%m', date) instead of MONTH(date)
- Use DATE(timestamp) to extract date part
"""
    elif "syntax error" in error_lower:
        error_hints = """
SYNTAX ERROR - Common fixes:
- Check for missing commas between SELECT columns
- Ensure all parentheses are matched
- Use single quotes for string literals
- Check GROUP BY includes all non-aggregated columns
"""
    elif "guardrail" in error_lower:
        error_hints = """
GUARDRAIL VIOLATION - The query must be exactly ONE read-only SELECT (CTEs allowed).
- Merge multiple statements into one using WITH ... / sub-queries / UNION ALL
- Remove any data-modifying or administrative keywords
"""

    prompt = f"""The following SQL query failed with an error. Please fix it.

{PROFILE.schema_info}

{error_hints}

Original Question: {question}

Failed SQL Query: {sql_query}

Error: {error}

Generate a corrected SQL query that will work. Return ONLY the SQL query without any explanation or markdown formatting:"""

    state["sql_query"] = _strip_fences(chat(_system_prompt("error_agent"), prompt, temperature=0))
    state["error"] = ""
    state["iteration"] = iteration + 1
    return state


_PLACEHOLDERS = ["[insert", "[x]", "[percentage", "[number", "[value", "[count"]


def analysis_agent(state: AgentState) -> AgentState:
    """Generate natural language answer from query results"""
    question = state["question"]
    sql_query = state["sql_query"]
    query_result = state["query_result"]

    if state.get("error") and not query_result:
        state["final_answer"] = f"I apologize, but I'm having trouble generating a correct SQL query for your question. Error: {state['error']}"
        return state

    if not query_result or query_result == "No results found.":
        state["final_answer"] = "The query executed but returned no results. This might mean there's no data matching your criteria, or the query needs adjustment."
        return state

    try:
        results_data = json.loads(query_result)
        if isinstance(results_data, list) and len(results_data) == 1 and isinstance(results_data[0], dict):
            result_summary = "QUERY RESULT (single row):\n" + "".join(
                f"  {k} = {v}\n" for k, v in results_data[0].items()
            )
        elif isinstance(results_data, list) and results_data and isinstance(results_data[0], dict):
            result_summary = f"QUERY RESULT ({len(results_data)} rows):\n" + json.dumps(results_data[:20], indent=2)
        else:
            result_summary = f"QUERY RESULT:\n{query_result}"
    except Exception:
        results_data = None
        result_summary = f"QUERY RESULT:\n{query_result}"

    prompt = f"""You are a helpful assistant that explains database query results in natural language.

Original Question: {question}

SQL Query Used: {sql_query}

{result_summary}

CRITICAL INSTRUCTIONS:
1. Use the ACTUAL NUMBERS from the query results above
2. DO NOT use placeholder text like [insert number], [X], [percentage], etc.
3. If a value is in the results, include the EXACT value in your answer
4. Format large numbers with commas (e.g., 93,357 not 93357)
5. Round percentages to 2 decimal places

Please provide a clear, concise answer to the original question based on the query results.

Answer:"""

    final_answer = chat(_system_prompt("analysis_agent"), prompt, temperature=0.3)

    # SAFETY CHECK: if the LLM left placeholders, build the answer directly from data
    if results_data and any(p in final_answer.lower() for p in _PLACEHOLDERS):
        if len(results_data) == 1 and isinstance(results_data[0], dict):
            final_answer = "Based on the query results:\n\n"
            for key, value in results_data[0].items():
                if isinstance(value, float):
                    final_answer += f"- **{key}**: {value:,.2f}\n"
                elif isinstance(value, int):
                    final_answer += f"- **{key}**: {value:,}\n"
                else:
                    final_answer += f"- **{key}**: {value}\n"
        else:
            final_answer = f"The query returned {len(results_data)} results. Here are the details:\n\n"
            for i, row in enumerate(results_data[:10]):
                if isinstance(row, dict):
                    final_answer += f"{i + 1}. " + ", ".join(f"{k}: {v}" for k, v in row.items()) + "\n"

    state["final_answer"] = final_answer
    return state


# --------------------------------------------------------------------------- #
# Routing
# --------------------------------------------------------------------------- #
def should_retry(state: AgentState) -> str:
    if state.get("error"):
        return "retry" if state.get("iteration", 0) <= MAX_SQL_RETRIES else "end"
    return "success"


def should_generate_graph(state: AgentState) -> str:
    return "viz_agent" if state.get("needs_graph", False) else "skip_graph"


def check_scope(state: AgentState) -> str:
    return "in_scope" if state.get("is_in_scope", True) else "out_of_scope"


def create_text2sql_graph():
    """Create the LangGraph state graph for Text2SQL with graph generation"""
    workflow = StateGraph(AgentState)

    workflow.add_node("guardrails_agent", guardrails_agent)
    workflow.add_node("sql_agent", sql_agent)
    workflow.add_node("execute_sql", execute_sql)
    workflow.add_node("analysis_agent", analysis_agent)
    workflow.add_node("error_agent", error_agent)
    workflow.add_node("decide_graph_need", decide_graph_need)
    workflow.add_node("viz_agent", viz_agent)

    workflow.set_entry_point("guardrails_agent")
    workflow.add_conditional_edges("guardrails_agent", check_scope, {"in_scope": "sql_agent", "out_of_scope": END})
    workflow.add_edge("sql_agent", "execute_sql")
    workflow.add_conditional_edges(
        "execute_sql", should_retry, {"success": "analysis_agent", "retry": "error_agent", "end": "analysis_agent"}
    )
    workflow.add_edge("error_agent", "execute_sql")
    workflow.add_edge("analysis_agent", "decide_graph_need")
    workflow.add_conditional_edges("decide_graph_need", should_generate_graph, {"viz_agent": "viz_agent", "skip_graph": END})
    workflow.add_edge("viz_agent", END)

    return workflow.compile()


text2sql_graph = create_text2sql_graph()


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def _initial_state(question: str) -> AgentState:
    return AgentState(
        question=question, sql_query="", query_result="", final_answer="", error="",
        iteration=0, needs_graph=False, graph_type="", graph_json="", is_in_scope=True,
    )


def process_question(question: str) -> dict:
    """Synchronously run the workflow and return the final state."""
    try:
        return text2sql_graph.invoke(_initial_state(question), config={"recursion_limit": RECURSION_LIMIT})
    except Exception as e:
        return {"error": str(e), "final_answer": f"An error occurred while processing your question: {e}"}


async def process_question_stream(question: str) -> AsyncIterator[dict]:
    """
    Stream workflow progress for the UI. Yields events:
      {"type": "node_start", "node"} / {"type": "node_end", "node", "output", "state"}
      {"type": "final", "result"} / {"type": "error", "error"}
    """
    state: dict = dict(_initial_state(question))
    try:
        async for update in text2sql_graph.astream(
            state, config={"recursion_limit": RECURSION_LIMIT}, stream_mode="updates"
        ):
            for node_name, output in update.items():
                output = output or {}
                state.update(output)
                yield {"type": "node_start", "node": node_name}
                yield {"type": "node_end", "node": node_name, "output": output, "state": dict(state)}
        yield {"type": "final", "result": state}
    except Exception as e:
        yield {"type": "error", "error": str(e)}


def generate_graph_visualization(output_path: str = "text2sql_workflow.png") -> str | None:
    """Render the LangGraph workflow to a PNG (uses the mermaid.ink web service)."""
    try:
        with open(output_path, "wb") as f:
            f.write(text2sql_graph.get_graph().draw_mermaid_png())
        return output_path
    except Exception as e:
        print(f"Error generating graph visualization: {e}")
        return None
