"""Text-to-SQL module: generates, validates, and securely executes read-only SQL queries."""

import re
import sqlite3
import time
from typing import Any
from google import genai
from insightflow.config import (
    DATABASE_PATH,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    SQL_ROW_LIMIT,
    SQL_TIMEOUT_SECONDS,
    retry_with_backoff,
)
from insightflow.schema import build_schema_description, get_database_tables


class SQLValidationError(Exception):
    """Raised when generated SQL fails security or validity checks."""
    pass


def clean_sql_response(text: str) -> str:
    """Strip markdown code blocks, explanatory text, and trailing semicolons."""
    # Match ```sql ... ``` or ``` ... ```
    match = re.search(r"```(?:sql)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
    sql = match.group(1) if match else text
    sql = sql.strip()
    # Strip any trailing semicolons
    while sql.endswith(";"):
        sql = sql[:-1].strip()
    return sql


def extract_cte_names(sql: str) -> set[str]:
    """Extract Common Table Expression (CTE) names from a WITH statement."""
    ctes: set[str] = set()
    with_match = re.match(r"^\s*WITH\s+([a-zA-Z0-9_,\s\(\)]+?)\s+AS\s*\(", sql, re.IGNORECASE)
    if with_match:
        # Simple extraction of the first CTE name before AS
        raw = with_match.group(1).strip()
        first_cte = re.split(r"[\s,\(]", raw)[0].lower()
        if first_cte:
            ctes.add(first_cte)
    # Also find subsequent CTE names: `, cte_name AS (`
    for match in re.finditer(r",\s*([a-zA-Z0-9_]+)\s+AS\s*\(", sql, re.IGNORECASE):
        ctes.add(match.group(1).lower())
    return ctes


def validate_sql(sql: str, valid_tables: set[str], max_limit: int = SQL_ROW_LIMIT) -> str:
    """
    Validate SQL statement against strict read-only safety rules.
    Returns sanitized SQL with enforced row LIMIT.
    """
    cleaned = clean_sql_response(sql)
    if not cleaned:
        raise SQLValidationError("Generated SQL query is empty.")

    # 1. Exactly one statement: reject internal semicolons
    if ";" in cleaned:
        raise SQLValidationError("Multiple SQL statements are strictly forbidden.")

    # 2. Must start with SELECT or WITH
    if not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE):
        raise SQLValidationError("Only read-only SELECT or WITH statements are allowed.")

    # 3. Disallow dangerous DDL / DML keywords anywhere as standalone tokens
    forbidden = r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|ATTACH|DETACH|CREATE|REPLACE|PRAGMA|VACUUM|EXEC|BEGIN|COMMIT|ROLLBACK)\b"
    if re.search(forbidden, cleaned, re.IGNORECASE):
        raise SQLValidationError("Dangerous SQL keyword detected; query rejected.")

    # 4. Check referenced table names exist in the database schema or CTEs
    ctes = extract_cte_names(cleaned)
    allowed_names = {t.lower() for t in valid_tables} | ctes

    # Find table names after FROM or JOIN
    matches = re.findall(r"\b(?:FROM|JOIN)\s+([a-zA-Z0-9_]+)", cleaned, re.IGNORECASE)
    for table_ref in matches:
        ref_lower = table_ref.lower()
        if ref_lower not in allowed_names:
            raise SQLValidationError(f"Referenced table or view '{table_ref}' does not exist in schema.")

    # 5. Enforce row LIMIT
    limit_match = re.search(r"\bLIMIT\s+(\d+)", cleaned, re.IGNORECASE)
    if limit_match:
        current_limit = int(limit_match.group(1))
        if current_limit > max_limit:
            cleaned = re.sub(r"\bLIMIT\s+\d+", f"LIMIT {max_limit}", cleaned, flags=re.IGNORECASE)
    else:
        cleaned = f"{cleaned} LIMIT {max_limit}"

    return cleaned


def execute_readonly_sql(
    sql: str,
    db_path=DATABASE_PATH,
    timeout_seconds: float = SQL_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Execute validated read-only SQL against SQLite with a timeout."""
    start_time = time.time()

    def progress_callback():
        if time.time() - start_time > timeout_seconds:
            return 1  # Interrupt query execution
        return 0

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=timeout_seconds)
    try:
        conn.set_progress_handler(progress_callback, 1000)
        cursor = conn.cursor()
        cursor.execute(sql)
        columns = [desc[0] for desc in cursor.description] if cursor.description else []
        rows = cursor.fetchall()
        return {"success": True, "sql": sql, "columns": columns, "rows": rows, "error": None}
    except Exception as e:
        return {"success": False, "sql": sql, "columns": [], "rows": [], "error": str(e)}
    finally:
        conn.close()


def generate_sql_query(
    question: str,
    schema_text: str,
    client: genai.Client | None = None,
    err_context: str | None = None,
) -> str:
    """Call Gemini to convert natural language question to SQLite SQL query."""
    if client is None:
        client = genai.Client(api_key=GEMINI_API_KEY)

    prompt = (
        f"You are an expert SQLite data analyst for Brazilian E-Commerce.\n"
        f"Given this database schema:\n{schema_text}\n\n"
        f"Question: {question}\n"
    )
    if err_context:
        prompt += (
            f"\nA previous attempt failed with error:\n{err_context}\n"
            f"Please repair the query so it is valid SQLite syntax and executes successfully.\n"
        )
    prompt += (
        "Respond ONLY with a single executable SQLite query inside ```sql code block.\n"
        "Do not include explanatory text."
    )

    response = retry_with_backoff(
        client.models.generate_content,
        model=GEMINI_MODEL,
        contents=prompt,
    )
    return clean_sql_response(response.text)


def run_sql_tool(
    question: str,
    client: genai.Client | None = None,
    db_path=DATABASE_PATH,
) -> dict[str, Any]:
    """
    End-to-end Text-to-SQL: Generate, validate, execute, with ONE repair attempt on error.
    """
    schema_text = build_schema_description(db_path)
    valid_tables = get_database_tables(db_path)

    # First attempt
    raw_sql = generate_sql_query(question, schema_text, client=client)
    try:
        safe_sql = validate_sql(raw_sql, valid_tables)
        result = execute_readonly_sql(safe_sql, db_path=db_path)
    except SQLValidationError as ve:
        result = {"success": False, "sql": raw_sql, "columns": [], "rows": [], "error": str(ve)}

    # If execution or validation failed, attempt ONE repair
    if not result["success"]:
        repair_context = f"SQL: {result['sql']}\nError: {result['error']}"
        try:
            repaired_raw = generate_sql_query(question, schema_text, client=client, err_context=repair_context)
            safe_repaired = validate_sql(repaired_raw, valid_tables)
            result = execute_readonly_sql(safe_repaired, db_path=db_path)
        except Exception as e:
            result = {"success": False, "sql": result.get("sql", ""), "columns": [], "rows": [], "error": f"Repair failed: {e}"}

    return result
