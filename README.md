# AI Business Analytics Assistant

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1.0-blue)
![Chainlit](https://img.shields.io/badge/Chainlit-2.9-orange)
![OpenAI](https://img.shields.io/badge/OpenAI-GPT--4o--mini-green)
![SQLite](https://img.shields.io/badge/SQLite-Read--only-003B57?logo=sqlite)
![Plotly](https://img.shields.io/badge/Plotly-Interactive_Charts-purple)
![License](https://img.shields.io/badge/License-MIT-success)

A multi-agent **Text-to-SQL analytics assistant**. Ask a business question in plain English. A LangGraph workflow checks that the question is in scope, writes a SQLite query, validates it as read-only, runs it, and fixes its own SQL errors. It then explains the result and, when a chart helps, draws an interactive Plotly chart. Everything streams live into a Chainlit chat UI.

> **Proprietary IP Note:** The production maritime SaaS code (Nautarex) is private. This repository shows the same Text-to-SQL architecture on public and synthetic datasets.

---

## Application Demo

The following demonstrations use a synthetic maritime fleet
operations database and showcase the end-to-end workflow:
natural language queries, SQL generation, analytical insights
and interactive Plotly visualizations.

### Demo 1 — Vessel Fuel Consumption and Efficiency

**Question:** Compare total fuel consumed and fuel per nautical
mile across all vessels.

**Generated SQL Query**

![SQL Generation](Screenshots/Question1_Part1.png)

**Analytical Insights**

![Fuel Consumption Analysis](Screenshots/Question1_Part2.png)

**Interactive Scatter Chart**

![Fuel Efficiency Visualization](Screenshots/Question1_Part3.png)

### Demo 2 — Bunkering Expenditure by Port and Fuel Grade

**Question:** Show total bunkering spend by port and fuel grade.

**Generated SQL Query**

![SQL Generation](Screenshots/Question2_Part1.png)

**Analytical Insights**

![Bunkering Expenditure Analysis](Screenshots/Question2_Part2.png)

**Interactive Bar Chart**

![Bunkering Expenditure Visualization](Screenshots/Question2_Part3.png)

---

## Architecture

```mermaid
flowchart TD
    U["User (Chainlit UI - app.py)"] --> G["guardrails_agent<br/>scope / greeting check"]
    G -- out of scope / greeting --> E((END))
    G -- in scope --> S["sql_agent<br/>NL -> SQLite (schema + hints)"]
    S --> X["execute_sql"]
    X --> V{"sql_guardrails.validate_sql<br/>single read-only SELECT/CTE?"}
    V -- rejected --> R
    V -- ok --> DB[("SQLite<br/>opened mode=ro<br/>+ query timeout")]
    DB -- SQL error --> R["error_agent<br/>self-healing rewrite (max 3)"]
    R --> X
    DB -- rows --> A["analysis_agent<br/>NL insight"]
    A --> D["decide_graph_need"]
    D -- no chart --> E
    D -- chart --> P["viz_agent<br/>LLM-generated Plotly"]
    P --> E
```

| Layer | Module | Responsibility |
|---|---|---|
| UI | [`app.py`](app.py) | Chainlit entry point; streams each node as a step and renders Plotly charts inline |
| Orchestration | [`src/graph.py`](src/graph.py) | `AgentState`, agents, routing, read-only DB access, `process_question[_stream]` |
| Safety | [`src/sql_guardrails.py`](src/sql_guardrails.py) | `sqlparse` checks: one statement only, `SELECT`/`WITH` only, no write/DDL/admin keywords |
| Visualization | [`src/visualizer.py`](src/visualizer.py) | Decides whether a chart is useful; generates and runs the Plotly code |
| Config | [`src/config.py`](src/config.py) | Env settings, agent prompts, **domain profiles** (schema, scope, hints) |
| LLM | [`src/llm.py`](src/llm.py) | OpenAI client created on first use (modules import without an API key) |

### SQL safety, in layers
1. **Prompting:** the SQL and error agents are told to return exactly one read-only `SELECT`.
2. **`sql_guardrails.validate_sql`:** parses the query and rejects multiple statements, any non-`SELECT` type (including `WITH ... DELETE`), and keywords such as `INSERT`, `DROP`, `PRAGMA`, `ATTACH` or `load_extension`. Words inside string literals and comments are ignored.
3. **Read-only connection:** SQLite is opened with `?mode=ro`, so writes fail at the engine level too.
4. **Timeout and row cap:** long queries are interrupted (`QUERY_TIMEOUT_SECONDS`), and results are capped (`MAX_RESULT_ROWS`).

Rejected queries go to `error_agent`, which rewrites them, the same way it handles ordinary SQL errors.

---

## Datasets (domain profiles)

Select with `DOMAIN` in `.env`:

| `DOMAIN` | Database | Tables | How to build |
|---|---|---|---|
| `fleet` *(default)* | `data/fleet_operations.db` | `vessels`, `voyage_legs`, `bunker_deliveries` | `python data/build_sample_db.py` (synthetic, seeded, no download) |
| `ecommerce` | `data/ecommerce.db` | Olist: `customers`, `orders`, `order_items`, `order_payments`, `order_reviews`, `products`, `sellers`, `geolocation`, `product_category_name_translation` | Put the [Kaggle Olist CSVs](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) in `data/olist/`, then run `python data/build_olist_db.py` |

To add a dataset, define a new `DomainProfile` in `src/config.py` (schema text, scope topics, examples, SQL hints).

---

## Sample queries

**Fleet operations (synthetic)**
- How many vessels are in the fleet by type?
- What is the total bunker spend per month in 2024?
- Which 5 vessels have the best fuel efficiency (MT per 100 nm)?
- What is the quantity-weighted average VLSFO price by port?
- Which departure → arrival routes carried the most cargo tonnes?
- Compare average speed and fuel burn for laden vs ballast legs.

**E-commerce (Olist)**
- How many orders were delivered?
- What are the top 10 product categories by sales?
- Show me the order status distribution.
- Among delivered orders, what percentage arrived late, by month?
- What percentage of customers placed more than one order, and how does their average order value compare?

Out-of-scope questions ("Tell me a joke") and write requests ("Delete all vessels") are refused.

---

## Setup

### Local
```bash
git clone https://github.com/AShirsat96/AI-Business-Analytics-Assistant.git
cd AI-Business-Analytics-Assistant
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env            # then set OPENAI_API_KEY
python data/build_sample_db.py  # creates data/fleet_operations.db

chainlit run app.py             # http://localhost:8000
```

### Docker
```bash
docker build -t analytics-assistant .
docker run --rm -p 8000:8000 --env-file .env analytics-assistant
```
The image builds the synthetic fleet DB at build time. To use Olist instead, mount it:
`-v $(pwd)/data/ecommerce.db:/app/data/ecommerce.db -e DOMAIN=ecommerce`.

### Tests
```bash
python -m pytest -v
```
The tests cover the SQL guardrails (allowed and rejected queries, multiple statements, empty input) and the synthetic DB generator. They don't need an API key or network access.

---

## Repository structure

```text
AI-Business-Analytics-Assistant/
├── app.py                     # Chainlit entry point
├── src/
│   ├── config.py              # settings, agent prompts, domain profiles
│   ├── graph.py               # LangGraph workflow + read-only DB execution
│   ├── sql_guardrails.py      # sqlparse read-only / single-statement validator
│   ├── visualizer.py          # chart decision + Plotly generation
│   └── llm.py                 # OpenAI client helper
├── data/
│   ├── build_sample_db.py     # synthetic fleet_operations.db
│   └── build_olist_db.py      # Olist CSVs -> ecommerce.db
├── tests/
│   ├── test_sql_guardrails.py
│   └── test_sample_db.py
├── notebooks/
│   └── agentic_text2sql_analytics.ipynb   # original prototype
├── chainlit.md
├── text2sql_workflow.png
├── Dockerfile
├── requirements.txt
└── .env.example
```

---

## Configuration

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | – | Required |
| `OPENAI_MODEL` | `gpt-4o-mini` | Chat model for all agents |
| `DOMAIN` | `fleet` | `fleet` or `ecommerce` |
| `DB_PATH` | profile default | Override database file |
| `QUERY_TIMEOUT_SECONDS` | `30` | Per-query timeout |
| `MAX_RESULT_ROWS` | `100` | Rows passed to the analysis/visualization agents |
| `MAX_SQL_RETRIES` | `3` | Self-healing attempts |
| `GENERATE_WORKFLOW_DIAGRAM` | `false` | Render `text2sql_workflow.png` at startup |

---

## About the Author

**Aniket Shirsat** - AI Engineer | Data Scientist | Generative AI
🌐 https://aniketdshirsat.com · 💼 https://www.linkedin.com/in/aniketshirsatsg/ 

## License
MIT
