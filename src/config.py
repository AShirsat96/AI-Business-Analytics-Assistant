"""
Central configuration: environment settings, LLM agent configs and domain profiles.

A *domain profile* bundles everything that is dataset-specific (schema description,
guardrail scope text, greeting, SQL hints). Select one with the ``DOMAIN`` env var:

* ``fleet``     - synthetic maritime DB built by ``data/build_sample_db.py`` (default)
* ``ecommerce`` - original Olist e-commerce DB built by ``data/build_olist_db.py``
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# --------------------------------------------------------------------------- #
# Runtime settings
# --------------------------------------------------------------------------- #
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
DOMAIN = os.getenv("DOMAIN", "fleet").lower()
QUERY_TIMEOUT_SECONDS = int(os.getenv("QUERY_TIMEOUT_SECONDS", "30"))
MAX_RESULT_ROWS = int(os.getenv("MAX_RESULT_ROWS", "100"))
MAX_SQL_RETRIES = int(os.getenv("MAX_SQL_RETRIES", "3"))
RECURSION_LIMIT = int(os.getenv("RECURSION_LIMIT", "50"))

# --------------------------------------------------------------------------- #
# Agent definitions (unchanged from the notebook prototype)
# --------------------------------------------------------------------------- #
AGENT_CONFIGS = {
    "guardrails_agent": {
        "role": "Security and Scope Manager",
        "system_prompt": "You are a strict guardrails system that filters questions to ensure they are relevant to {domain_label} data analysis or identifies greetings.",
    },
    "sql_agent": {
        "role": "SQL Expert",
        "system_prompt": "You are a senior SQL developer specializing in {domain_label} databases. Generate only valid SQLite queries without any formatting or explanation.",
    },
    "analysis_agent": {
        "role": "Data Analyst",
        "system_prompt": "You are a helpful data analyst that explains database query results in natural language with clear insights.",
    },
    "viz_agent": {
        "role": "Visualization Specialist",
        "system_prompt": "You are a data visualization expert. Generate clean, executable Plotly code without any markdown formatting or explanations.",
    },
    "error_agent": {
        "role": "Error Recovery Specialist",
        "system_prompt": "You diagnose and fix SQL errors with expert knowledge of database schemas and query optimization.",
    },
}


@dataclass(frozen=True)
class DomainProfile:
    name: str
    label: str                       # e.g. "e-commerce"
    db_path: Path
    schema_info: str
    scope_topics: list[str]          # bullet list of what the DB covers
    in_scope_examples: list[str]
    welcome_examples: list[str]
    greeting: str
    # (keywords, hint) pairs injected into the SQL prompt when keywords match
    sql_hints: list[tuple[tuple[str, ...], str]] = field(default_factory=list)
    column_error_hints: str = ""

    @property
    def out_of_scope_message(self) -> str:
        topics = "\n".join(f"- {t}" for t in self.scope_topics)
        return (
            "I apologize, but your question appears to be out of scope. "
            f"I can only answer questions about the {self.label} data, including:\n\n"
            f"{topics}\n\nPlease ask a question related to the {self.label} database."
        )


# --------------------------------------------------------------------------- #
# E-commerce profile (original notebook behaviour)
# --------------------------------------------------------------------------- #
ECOMMERCE_SCHEMA = """
Database Schema for E-commerce System:

1. customers
   - customer_id (TEXT): Order-level identifier (DIFFERENT for each order, even same customer!)
   - customer_unique_id (TEXT): TRUE unique customer identifier (USE THIS for customer analytics!)
   - customer_zip_code_prefix (INTEGER): Customer zip code
   - customer_city (TEXT): Customer city
   - customer_state (TEXT): Customer state

2. orders
   - order_id (TEXT): Unique order identifier
   - customer_id (TEXT): Foreign key to customers (NOTE: same customer can have different customer_id per order)
   - order_status (TEXT): Order status (delivered, shipped, canceled, etc.)
   - order_purchase_timestamp (TEXT): When the order was placed (ISO format)
   - order_approved_at (TEXT): When payment was approved
   - order_delivered_carrier_date (TEXT): When order was handed to carrier
   - order_delivered_customer_date (TEXT): When customer received the order
   - order_estimated_delivery_date (TEXT): Estimated delivery date

3. order_items
   - order_id (TEXT): Foreign key to orders
   - order_item_id (INTEGER): Item sequence number within order
   - product_id (TEXT): Foreign key to products
   - seller_id (TEXT): Foreign key to sellers
   - shipping_limit_date (TEXT): Shipping deadline
   - price (REAL): Item price
   - freight_value (REAL): Shipping cost

4. order_payments
   - order_id (TEXT): Foreign key to orders
   - payment_sequential (INTEGER): Payment sequence number
   - payment_type (TEXT): Payment method (credit_card, boleto, voucher, debit_card)
   - payment_installments (INTEGER): Number of installments
   - payment_value (REAL): Payment amount

5. order_reviews
   - review_id (TEXT): Unique review identifier
   - order_id (TEXT): Foreign key to orders
   - review_score (INTEGER): Review score (1-5, where 1=worst, 5=best)
   - review_comment_title (TEXT): Review title
   - review_comment_message (TEXT): Review message
   - review_creation_date (TEXT): When review was created
   - review_answer_timestamp (TEXT): When review was answered

6. products
   - product_id (TEXT): Unique product identifier
   - product_category_name (TEXT): Product category (in Portuguese)
   - product_name_lenght (REAL): Product name length
   - product_description_lenght (REAL): Product description length
   - product_photos_qty (REAL): Number of product photos
   - product_weight_g (REAL): Product weight in grams
   - product_length_cm (REAL): Product length in cm
   - product_height_cm (REAL): Product height in cm
   - product_width_cm (REAL): Product width in cm

7. sellers
   - seller_id (TEXT): Unique seller identifier
   - seller_zip_code_prefix (INTEGER): Seller zip code
   - seller_city (TEXT): Seller city
   - seller_state (TEXT): Seller state

8. geolocation (LARGE TABLE - always use LIMIT!)
   - geolocation_zip_code_prefix (INTEGER): Zip code prefix
   - geolocation_lat (REAL): Latitude
   - geolocation_lng (REAL): Longitude
   - geolocation_city (TEXT): City name
   - geolocation_state (TEXT): State code

9. product_category_name_translation
   - product_category_name (TEXT): Category name in Portuguese
   - product_category_name_english (TEXT): Category name in English

=== CRITICAL NOTES ===

CUSTOMER IDENTIFICATION (VERY IMPORTANT!):
- customer_id: Changes for EACH ORDER (same person gets new customer_id per order)
- customer_unique_id: TRUE unique identifier for a customer across all orders
- For ANY customer-level analysis (repeat customers, one-time customers, customer counts), 
  you MUST use customer_unique_id, NOT customer_id!

SQLITE DATE FUNCTIONS:
- Days between dates: JULIANDAY(date2) - JULIANDAY(date1)
- Extract year: STRFTIME('%Y', timestamp)
- Extract year-month: STRFTIME('%Y-%m', timestamp)
- Date only: DATE(timestamp)
- DO NOT USE: DATEDIFF(), DATEADD(), YEAR(), MONTH() - these don't exist in SQLite!

LATE DELIVERY DETECTION:
- Late = DATE(order_delivered_customer_date) > DATE(order_estimated_delivery_date)
- Always filter: WHERE order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL

EFFICIENT PATTERNS:
- For one-time vs repeat customers, use GROUP BY customer_unique_id HAVING COUNT(...)
- Avoid NOT IN with large subqueries - use LEFT JOIN or GROUP BY instead
"""

ECOMMERCE = DomainProfile(
    name="ecommerce",
    label="e-commerce",
    db_path=PROJECT_ROOT / "data" / "ecommerce.db",
    schema_info=ECOMMERCE_SCHEMA,
    scope_topics=[
        "Customer information and locations",
        "Orders and order status",
        "Products and categories",
        "Sellers and their performance",
        "Payment information",
        "Reviews and ratings",
        "Shipping and delivery data",
    ],
    in_scope_examples=[
        "How many orders were placed last month?",
        "What are the top selling products?",
        "Show me customer distribution by state",
        "What is the average order value?",
        "Which sellers have the highest ratings?",
    ],
    welcome_examples=[
        "How many orders were delivered?",
        "What are the top 5 product categories by sales?",
        "Show me orders from São Paulo",
        "What's the average review score?",
        "Which sellers have the most orders?",
    ],
    greeting="Hi! I am your e-commerce assistant. I can answer all the queries related to orders, customers, products, sellers, payments, and reviews between 2016-2018. How can I help you today?",
    sql_hints=[
        (
            ("customer", "repeat", "one-time", "never", "retention", "churn", "first purchase"),
            """
IMPORTANT FOR THIS QUERY:
- Use customer_unique_id (NOT customer_id) to identify unique customers
- customer_id changes per order, customer_unique_id is the true unique identifier
- For repeat customers: GROUP BY customer_unique_id HAVING COUNT(DISTINCT order_id) > 1
- For one-time customers: GROUP BY customer_unique_id HAVING COUNT(DISTINCT order_id) = 1
""",
        ),
        (
            ("delivery", "late", "on-time", "early", "days", "arrived", "estimated"),
            """
IMPORTANT FOR THIS QUERY:
- Late delivery: DATE(order_delivered_customer_date) > DATE(order_estimated_delivery_date)
- Days calculation: JULIANDAY(date2) - JULIANDAY(date1)
- Always filter: WHERE order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL
- For monthly trends: GROUP BY STRFTIME('%Y-%m', order_purchase_timestamp)
""",
        ),
    ],
    column_error_hints="""
COLUMN ERROR - Check these common mistakes:
- Use customer_unique_id (not customer_uid or unique_customer_id)
- Use order_purchase_timestamp (not purchase_date or order_date)
- Use review_score (not rating or score)
- Use product_category_name (not category or category_name)
""",
)

# --------------------------------------------------------------------------- #
# Fleet operations profile (synthetic sample DB)
# --------------------------------------------------------------------------- #
FLEET_SCHEMA = """
Database Schema for Fleet Operations (synthetic maritime data):

1. vessels
   - vessel_id (INTEGER): Primary key
   - imo_number (TEXT): Unique 7-digit IMO number
   - vessel_name (TEXT): Vessel name
   - vessel_type (TEXT): Bulk Carrier, Oil Tanker, Container Ship, LNG Carrier, Chemical Tanker
   - flag_state (TEXT): Flag of registry (e.g. Singapore, Panama, Liberia)
   - dwt (INTEGER): Deadweight tonnage
   - year_built (INTEGER): Build year
   - operator (TEXT): Operating company

2. voyage_legs
   - leg_id (INTEGER): Primary key
   - vessel_id (INTEGER): Foreign key to vessels
   - departure_port (TEXT): Port of departure
   - arrival_port (TEXT): Port of arrival
   - departure_time (TEXT): ISO timestamp of departure
   - arrival_time (TEXT): ISO timestamp of arrival
   - distance_nm (REAL): Distance sailed in nautical miles
   - cargo_type (TEXT): Cargo carried (or 'Ballast')
   - cargo_tonnes (REAL): Cargo quantity in tonnes (0 for ballast)
   - fuel_consumed_mt (REAL): Fuel burned on the leg in metric tonnes
   - avg_speed_knots (REAL): Average speed in knots

3. bunker_deliveries
   - delivery_id (INTEGER): Primary key
   - vessel_id (INTEGER): Foreign key to vessels
   - port (TEXT): Bunkering port
   - delivery_date (TEXT): ISO date of delivery
   - fuel_grade (TEXT): VLSFO, HSFO, MGO, LNG
   - quantity_mt (REAL): Quantity delivered in metric tonnes
   - price_usd_per_mt (REAL): Unit price in USD per metric tonne
   - supplier (TEXT): Bunker supplier

=== CRITICAL NOTES ===
- Total bunker cost = quantity_mt * price_usd_per_mt
- Fuel efficiency (MT per 100 nm) = SUM(fuel_consumed_mt) * 100.0 / SUM(distance_nm)
- Voyage duration in hours: (JULIANDAY(arrival_time) - JULIANDAY(departure_time)) * 24
- Year-month: STRFTIME('%Y-%m', departure_time)
- DO NOT USE: DATEDIFF(), DATEADD(), YEAR(), MONTH() - these don't exist in SQLite!
- Data covers 2023-01-01 to 2024-12-31.
"""

FLEET = DomainProfile(
    name="fleet",
    label="fleet operations",
    db_path=PROJECT_ROOT / "data" / "fleet_operations.db",
    schema_info=FLEET_SCHEMA,
    scope_topics=[
        "Vessels, types, flags and operators",
        "Voyage legs, ports, distances and cargo",
        "Fuel consumption and speed",
        "Bunker deliveries, fuel grades, prices and suppliers",
    ],
    in_scope_examples=[
        "Which vessel consumed the most fuel last year?",
        "What is the average VLSFO price by port?",
        "Show monthly cargo volume",
        "Which operator has the largest fleet by DWT?",
    ],
    welcome_examples=[
        "How many vessels are in the fleet by type?",
        "What is the total bunker spend per month in 2024?",
        "Which 5 vessels have the best fuel efficiency per 100 nm?",
        "What is the average VLSFO price by port?",
        "Which routes carry the most cargo?",
    ],
    greeting="Hi! I am your fleet operations assistant. I can answer questions about vessels, voyage legs, fuel consumption and bunker deliveries (2023-2024). How can I help you today?",
    sql_hints=[
        (
            ("cost", "spend", "price", "bunker", "expensive"),
            """
IMPORTANT FOR THIS QUERY:
- Bunker cost = quantity_mt * price_usd_per_mt (table bunker_deliveries)
- Weighted avg price = SUM(quantity_mt * price_usd_per_mt) / SUM(quantity_mt)
""",
        ),
        (
            ("efficien", "consumption", "fuel", "speed", "duration", "hours"),
            """
IMPORTANT FOR THIS QUERY:
- Fuel efficiency (MT per 100 nm) = SUM(fuel_consumed_mt) * 100.0 / SUM(distance_nm)
- Duration hours = (JULIANDAY(arrival_time) - JULIANDAY(departure_time)) * 24
""",
        ),
    ],
    column_error_hints="""
COLUMN ERROR - Check these common mistakes:
- Use vessel_name (not name), vessel_type (not type)
- Use fuel_consumed_mt in voyage_legs, quantity_mt in bunker_deliveries
- Use departure_time / arrival_time (not start_date / end_date)
""",
)

DOMAIN_PROFILES = {p.name: p for p in (FLEET, ECOMMERCE)}

if DOMAIN not in DOMAIN_PROFILES:
    raise ValueError(f"Unknown DOMAIN '{DOMAIN}'. Choose one of {list(DOMAIN_PROFILES)}.")

PROFILE: DomainProfile = DOMAIN_PROFILES[DOMAIN]
DB_PATH = Path(os.getenv("DB_PATH", str(PROFILE.db_path)))
