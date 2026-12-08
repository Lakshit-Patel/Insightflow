"""Schema extraction and compact representation for LLM SQL generation."""

import sqlite3
from pathlib import Path
from insightflow.config import DATABASE_PATH

# Standard relationship / join hints to guide LLM query generation
FOREIGN_KEY_HINTS: list[str] = [
    "orders.customer_id = customers.customer_id",
    "order_items.order_id = orders.order_id",
    "order_items.product_id = products.product_id",
    "order_items.seller_id = sellers.seller_id",
    "order_payments.order_id = orders.order_id",
    "order_reviews.order_id = orders.order_id",
    "products.product_category_name = product_category_name_translation.product_category_name",
]

# Important column notes (values, formats)
COLUMN_NOTES: list[str] = [
    "orders.order_status values: 'delivered', 'shipped', 'canceled', 'invoiced', 'processing', 'created', 'approved', 'unavailable'.",
    "order_payments.payment_type values: 'credit_card', 'boleto', 'voucher', 'debit_card', 'not_defined'.",
    "order_reviews.review_score: integer scale 1 (poor) to 5 (excellent).",
    "Timestamps are stored as text in ISO format 'YYYY-MM-DD HH:MM:SS'. Use strftime('%Y', col) or date(col) for date filtering.",
    "revenue / order value: sum of order_items.price or order_payments.payment_value. freight_value is shipping cost.",
]

_CACHED_SCHEMA: str | None = None
_CACHED_TABLES: set[str] | None = None


def get_database_tables(db_path: Path = DATABASE_PATH) -> set[str]:
    """Return the set of valid table and view names in the database."""
    global _CACHED_TABLES
    if _CACHED_TABLES is not None:
        return _CACHED_TABLES

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%';")
        tables = {row[0].lower() for row in cursor.fetchall()}
        _CACHED_TABLES = tables
        return tables
    finally:
        conn.close()


def build_schema_description(db_path: Path = DATABASE_PATH, force_refresh: bool = False) -> str:
    """
    Inspect SQLite database and construct a compact text schema description
    including tables, columns, types, foreign key relationships, and domain hints.
    """
    global _CACHED_SCHEMA, _CACHED_TABLES
    if _CACHED_SCHEMA is not None and not force_refresh:
        return _CACHED_SCHEMA

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        cursor = conn.cursor()
        # Fetch base tables only (skip alias views for compactness in prompt)
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;")
        tables = [row[0] for row in cursor.fetchall()]

        schema_lines: list[str] = ["# SQLite Database Schema:"]

        for table in tables:
            cursor.execute(f"PRAGMA table_info({table});")
            col_info = cursor.fetchall()
            cols = [f"{col[1]} ({col[2] or 'TEXT'})" for col in col_info]
            schema_lines.append(f"- **{table}**: {', '.join(cols)}")

        schema_lines.append("\n# Foreign Key Join Hints:")
        for hint in FOREIGN_KEY_HINTS:
            schema_lines.append(f"- {hint}")

        schema_lines.append("\n# Business Logic & SQL Rules:")
        for note in COLUMN_NOTES:
            schema_lines.append(f"- {note}")
        schema_lines.append("- SQLite dialect: do NOT use non-standard functions; write valid SQLite syntax.")
        schema_lines.append("- Always prefix aggregate aliases or use clear column names.")

        _CACHED_SCHEMA = "\n".join(schema_lines)
        _CACHED_TABLES = {t.lower() for t in tables}
        return _CACHED_SCHEMA
    finally:
        conn.close()


if __name__ == "__main__":
    desc = build_schema_description()
    print(desc)
