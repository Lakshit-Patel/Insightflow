"""Load Olist Brazilian E-Commerce CSV files into SQLite database."""

import sqlite3
from pathlib import Path
import pandas as pd
from insightflow.config import DATA_DIR, DATABASE_PATH


# Mapping from CSV filename to canonical SQLite table name
CSV_TABLE_MAP: dict[str, str] = {
    "olist_orders_dataset.csv": "orders",
    "olist_order_items_dataset.csv": "order_items",
    "olist_order_payments_dataset.csv": "order_payments",
    "olist_order_reviews_dataset.csv": "order_reviews",
    "olist_products_dataset.csv": "products",
    "olist_customers_dataset.csv": "customers",
    "olist_sellers_dataset.csv": "sellers",
    "olist_geolocation_dataset.csv": "geolocation",
    "product_category_name_translation.csv": "product_category_name_translation",
}

# Key columns to index for performant analytical joins
INDEX_DEFINITIONS: list[str] = [
    "CREATE INDEX IF NOT EXISTS idx_orders_order_id ON orders(order_id);",
    "CREATE INDEX IF NOT EXISTS idx_orders_customer_id ON orders(customer_id);",
    "CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items(order_id);",
    "CREATE INDEX IF NOT EXISTS idx_order_items_product_id ON order_items(product_id);",
    "CREATE INDEX IF NOT EXISTS idx_order_items_seller_id ON order_items(seller_id);",
    "CREATE INDEX IF NOT EXISTS idx_customers_customer_id ON customers(customer_id);",
    "CREATE INDEX IF NOT EXISTS idx_products_product_id ON products(product_id);",
    "CREATE INDEX IF NOT EXISTS idx_payments_order_id ON order_payments(order_id);",
    "CREATE INDEX IF NOT EXISTS idx_reviews_order_id ON order_reviews(order_id);",
]


def get_canonical_table_name(csv_path: Path) -> str:
    """Derive canonical table name from CSV filename."""
    fname = csv_path.name
    if fname in CSV_TABLE_MAP:
        return CSV_TABLE_MAP[fname]
    # Fallback rule: remove _dataset and extension
    clean = fname.replace("_dataset.csv", "").replace(".csv", "")
    if clean.startswith("olist_"):
        clean = clean[len("olist_"):]
    return clean


def load_all_csvs(data_dir: Path = DATA_DIR, db_path: Path = DATABASE_PATH) -> dict[str, int]:
    """
    Read all CSV files from data_dir and load them into SQLite db_path.
    Returns a dictionary of {table_name: row_count}.
    """
    if not data_dir.exists():
        raise FileNotFoundError(f"Data directory '{data_dir}' does not exist.")

    csv_files = sorted(list(data_dir.glob("*.csv")))
    if not csv_files:
        raise ValueError(f"No CSV files found in '{data_dir}'.")

    # Connect to SQLite in read-write create mode
    conn = sqlite3.connect(db_path)
    table_counts: dict[str, int] = {}

    try:
        cursor = conn.cursor()

        for csv_file in csv_files:
            table_name = get_canonical_table_name(csv_file)
            print(f"Loading {csv_file.name} -> table '{table_name}'...")

            # Use utf-8-sig to handle possible BOM
            df = pd.read_csv(csv_file, encoding="utf-8-sig", low_memory=False)

            # Clean column names (strip whitespace)
            df.columns = [c.strip() for c in df.columns]

            # Write DataFrame to SQLite table
            df.to_sql(name=table_name, con=conn, if_exists="replace", index=False)
            table_counts[table_name] = len(df)

            # Create an alias view with 'olist_' prefix if applicable so both forms work
            if not table_name.startswith("olist_") and table_name != "product_category_name_translation":
                cursor.execute(f"CREATE VIEW IF NOT EXISTS olist_{table_name} AS SELECT * FROM {table_name};")

        # Build indexes on frequent join and lookup columns
        for index_sql in INDEX_DEFINITIONS:
            cursor.execute(index_sql)

        conn.commit()
    finally:
        conn.close()

    return table_counts


def print_database_summary(db_path: Path = DATABASE_PATH) -> None:
    """Print all loaded tables, column names, and row counts from the database."""
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table', 'view') ORDER BY type, name;")
        items = cursor.fetchall()

        print("\n" + "=" * 60)
        print("DATABASE SUMMARY (insightflow.db)")
        print("=" * 60)

        for name, item_type in items:
            # Count rows
            cursor.execute(f"SELECT COUNT(*) FROM {name};")
            count = cursor.fetchone()[0]

            # Get column info
            cursor.execute(f"PRAGMA table_info({name});")
            columns = [f"{col[1]} ({col[2]})" for col in cursor.fetchall()]

            print(f"[{item_type.upper()}] {name} ({count:,} rows)")
            print(f"  Columns: {', '.join(columns)}\n")

        print("=" * 60)
    finally:
        conn.close()


if __name__ == "__main__":
    print(f"Starting data ingestion from {DATA_DIR} to {DATABASE_PATH}...")
    counts = load_all_csvs()
    print(f"\nSuccessfully loaded {len(counts)} tables.")
    print_database_summary()
