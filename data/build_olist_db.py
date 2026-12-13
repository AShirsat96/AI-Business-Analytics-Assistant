"""
Build data/ecommerce.db from the Olist Brazilian E-commerce CSVs (original dataset).

1. Download https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce
2. Put the CSV files in data/olist/
3. Run: python data/build_olist_db.py   and set DOMAIN=ecommerce in .env
"""

import sqlite3
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent
CSV_DIR = DATA_DIR / "olist"
DB_PATH = DATA_DIR / "ecommerce.db"

FILES = [
    "olist_customers_dataset.csv",
    "olist_orders_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_order_payments_dataset.csv",
    "olist_order_reviews_dataset.csv",
    "olist_products_dataset.csv",
    "olist_sellers_dataset.csv",
    "olist_geolocation_dataset.csv",
    "product_category_name_translation.csv",
]


def main() -> None:
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    for name in FILES:
        df = pd.read_csv(CSV_DIR / name)
        table_name = name.replace("olist_", "").replace("_dataset.csv", "").replace(".csv", "")
        df.to_sql(table_name, conn, index=False, if_exists="replace")
        print(f"Loaded: {name} -> {table_name} table ({df.shape[0]} rows, {df.shape[1]} columns)")
    conn.close()
    print(f"\nDatabase created: {DB_PATH}")


if __name__ == "__main__":
    main()
