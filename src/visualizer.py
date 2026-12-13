"""
Visualization agents: decide whether a chart helps, then have the LLM write Plotly
code that is executed against the query results.
"""

from __future__ import annotations

import json

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from src.config import AGENT_CONFIGS
from src.llm import chat


def decide_graph_need(state: dict) -> dict:
    """Decide if a graph visualization would be helpful for the query."""
    question = state["question"]
    query_result = state["query_result"]

    if not query_result or query_result == "No results found." or state.get("error"):
        state["needs_graph"] = False
        state["graph_type"] = ""
        return state

    prompt = f"""Analyze the following question and query results to determine if a graph visualization would be helpful.

Question: {question}

Query Results Sample:
{query_result[:500]}...

Determine:
1. Would a graph be helpful for this data? (YES/NO)
2. If yes, what type of graph? (bar, line, pie, scatter)

Consider:
- Trends over time → line chart
- Comparisons between categories → bar chart
- Proportions/percentages → pie chart
- Correlations → scatter plot
- Simple counts or single values → NO graph needed

Respond in JSON format:
{{"needs_graph": true/false, "graph_type": "bar/line/pie/scatter/none", "reason": "brief explanation"}}
"""
    content = chat(
        "You are a data visualization expert. Analyze queries and determine if visualization would add value.",
        prompt,
        temperature=0,
        json_mode=True,
    )
    decision = json.loads(content)
    state["needs_graph"] = decision.get("needs_graph", False)
    state["graph_type"] = decision.get("graph_type", "none")
    return state


def build_figure(plotly_code: str, df: pd.DataFrame) -> go.Figure:
    """Execute LLM-generated Plotly code with `df`, `pd`, `go`, `px` in scope."""
    plotly_code = plotly_code.replace("```python", "").replace("```", "").strip()
    exec_globals = {"df": df, "pd": pd, "json": json, "go": go, "px": px}
    exec(plotly_code, exec_globals)  # noqa: S102 - LLM output; runs on read-only query results
    fig = exec_globals.get("fig")
    if fig is None:
        raise ValueError("Generated code did not create a 'fig' variable")
    return fig


def viz_agent(state: dict) -> dict:
    """Generate a graph visualization from query results using LLM-generated Plotly code."""
    query_result = state["query_result"]
    graph_type = state["graph_type"]
    question = state["question"]
    plotly_code = None

    try:
        results = json.loads(query_result)
        if not results:
            state["graph_json"] = ""
            return state

        df = pd.DataFrame(results)
        columns = df.columns.tolist()
        sample_data = df.head(5).to_dict("records")

        prompt = f"""Generate Python code using Plotly to visualize the following data.

Question: {question}
Graph Type: {graph_type}
Columns: {columns}
Sample Data (first 5 rows): {json.dumps(sample_data, indent=2, default=str)}
Total Rows: {len(df)}

Requirements:
1. Use plotly.graph_objects or plotly.express
2. The data is already loaded as 'df' (a pandas DataFrame)
3. Create an appropriate {graph_type} chart
4. Limit data to top 20 rows if there are many rows
5. Add proper titles, labels, and formatting
6. The figure variable must be named 'fig'
7. Return ONLY the Python code, no explanations or markdown
8. Do NOT include any import statements
9. Do NOT include code to show the figure (no fig.show())
10. Make the visualization visually appealing with appropriate colors and layout
11. Update the layout for better interactivity (hover info, responsive sizing)

Generate the Plotly code:"""

        plotly_code = chat(AGENT_CONFIGS["viz_agent"]["system_prompt"], prompt, temperature=0.3)
        state["graph_json"] = build_figure(plotly_code, df).to_json()

    except Exception as e:
        print(f"Graph generation error: {e}")
        print(f"Generated code:\n{plotly_code or 'No code generated'}")
        state["graph_json"] = ""

    return state
