"""Unit tests for SQL validation and execution safety (all mocked, no network)."""

import sqlite3
import pytest
from unittest.mock import MagicMock
from insightflow.sql_tool import (
    SQLValidationError,
    clean_sql_response,
    execute_readonly_sql,
    run_sql_tool,
    validate_sql,
)

VALID_TABLES = {"orders", "customers", "order_items", "products", "sellers", "order_payments"}


class TestCleanSqlResponse:
    def test_strip_markdown_code_fences(self):
        raw = "```sql\nSELECT * FROM orders;\n```"
        assert clean_sql_response(raw) == "SELECT * FROM orders"

    def test_strip_generic_code_fences(self):
        raw = "```\nSELECT order_id FROM orders\n```"
        assert clean_sql_response(raw) == "SELECT order_id FROM orders"

    def test_strip_trailing_semicolons(self):
        raw = "SELECT * FROM orders;;;"
        assert clean_sql_response(raw) == "SELECT * FROM orders"


class TestValidateSql:
    def test_reject_empty_query(self):
        with pytest.raises(SQLValidationError, match="empty"):
            validate_sql("", VALID_TABLES)

    def test_reject_multiple_statements(self):
        with pytest.raises(SQLValidationError, match="Multiple SQL statements"):
            validate_sql("SELECT * FROM orders; DROP TABLE customers", VALID_TABLES)

    def test_reject_non_select_statement(self):
        with pytest.raises(SQLValidationError, match="Only read-only SELECT or WITH"):
            validate_sql("DELETE FROM orders WHERE order_id = 1", VALID_TABLES)

        with pytest.raises(SQLValidationError, match="Only read-only SELECT or WITH"):
            validate_sql("INSERT INTO orders VALUES (1, 2)", VALID_TABLES)

        with pytest.raises(SQLValidationError, match="Only read-only SELECT or WITH"):
            validate_sql("UPDATE orders SET order_status = 'test'", VALID_TABLES)

    def test_reject_dangerous_keywords(self):
        with pytest.raises(SQLValidationError, match="Dangerous SQL keyword"):
            validate_sql("SELECT * FROM orders WHERE (SELECT DROP TABLE users)", VALID_TABLES)

        with pytest.raises(SQLValidationError, match="Dangerous SQL keyword"):
            validate_sql("SELECT * FROM orders UNION PRAGMA table_info(orders)", VALID_TABLES)

    def test_reject_unknown_tables(self):
        with pytest.raises(SQLValidationError, match="does not exist in schema"):
            validate_sql("SELECT * FROM non_existent_table", VALID_TABLES)

        with pytest.raises(SQLValidationError, match="does not exist in schema"):
            validate_sql("SELECT * FROM orders JOIN secret_data ON orders.id = secret_data.id", VALID_TABLES)

    def test_allow_valid_single_table(self):
        sql = "SELECT order_id, order_status FROM orders"
        safe = validate_sql(sql, VALID_TABLES, max_limit=50)
        assert safe.startswith("SELECT order_id, order_status FROM orders")
        assert "LIMIT 50" in safe

    def test_allow_valid_join(self):
        sql = "SELECT o.order_id, c.customer_city FROM orders o JOIN customers c ON o.customer_id = c.customer_id"
        safe = validate_sql(sql, VALID_TABLES, max_limit=25)
        assert "LIMIT 25" in safe

    def test_allow_cte_in_with_clause(self):
        sql = (
            "WITH recent_orders AS (SELECT order_id FROM orders) "
            "SELECT * FROM recent_orders"
        )
        safe = validate_sql(sql, VALID_TABLES, max_limit=10)
        assert "LIMIT 10" in safe

    def test_enforce_limit_if_missing(self):
        sql = "SELECT * FROM orders"
        safe = validate_sql(sql, VALID_TABLES, max_limit=50)
        assert safe == "SELECT * FROM orders LIMIT 50"

    def test_clamp_excessive_limit(self):
        sql = "SELECT * FROM orders LIMIT 1000"
        safe = validate_sql(sql, VALID_TABLES, max_limit=50)
        assert safe == "SELECT * FROM orders LIMIT 50"

    def test_preserve_smaller_limit(self):
        sql = "SELECT * FROM orders LIMIT 5"
        safe = validate_sql(sql, VALID_TABLES, max_limit=50)
        assert safe == "SELECT * FROM orders LIMIT 5"


class TestSqlExecutionAndRepair:
    @pytest.fixture
    def test_db(self, tmp_path):
        """Create a temporary SQLite database for testing."""
        db_file = tmp_path / "test.db"
        conn = sqlite3.connect(db_file)
        conn.execute("CREATE TABLE orders (order_id TEXT, customer_id TEXT, price REAL);")
        conn.execute("INSERT INTO orders VALUES ('ord_1', 'cust_1', 99.5);")
        conn.commit()
        conn.close()
        return db_file

    def test_readonly_mode_prevents_writes(self, test_db):
        """Verify that execute_readonly_sql opens in read-only mode and rejects writes."""
        # Even if someone bypassed validate_sql, SQLite read-only mode must block it
        res = execute_readonly_sql("UPDATE orders SET price = 0", db_path=test_db)
        assert res["success"] is False
        assert "readonly" in res["error"].lower()

    def test_successful_execution(self, test_db):
        res = execute_readonly_sql("SELECT * FROM orders LIMIT 10", db_path=test_db)
        assert res["success"] is True
        assert res["columns"] == ["order_id", "customer_id", "price"]
        assert len(res["rows"]) == 1
        assert res["rows"][0] == ("ord_1", "cust_1", 99.5)

    def test_run_sql_tool_successful_mocked(self, test_db):
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.text = "```sql\nSELECT order_id FROM orders LIMIT 5;\n```"
        mock_client.models.generate_content.return_value = mock_response

        res = run_sql_tool("What are the order ids?", client=mock_client, db_path=test_db)
        assert res["success"] is True
        assert res["rows"] == [("ord_1",)]
        assert mock_client.models.generate_content.call_count == 1

    def test_run_sql_tool_repair_on_syntax_error(self, test_db):
        mock_client = MagicMock()

        # First attempt returns invalid SQL (typo in table)
        resp1 = MagicMock()
        resp1.text = "SELECT * FROM non_existent"

        # Second attempt (repair) returns valid SQL
        resp2 = MagicMock()
        resp2.text = "SELECT * FROM orders LIMIT 1"

        mock_client.models.generate_content.side_effect = [resp1, resp2]

        res = run_sql_tool("Get orders", client=mock_client, db_path=test_db)
        assert res["success"] is True
        assert len(res["rows"]) == 1
        assert mock_client.models.generate_content.call_count == 2

    def test_run_sql_tool_repair_failure_returns_error(self, test_db):
        mock_client = MagicMock()

        # Both attempts return invalid SQL
        resp1 = MagicMock()
        resp1.text = "SELECT * FROM non_existent"
        resp2 = MagicMock()
        resp2.text = "SELECT * FROM still_non_existent"

        mock_client.models.generate_content.side_effect = [resp1, resp2]

        res = run_sql_tool("Get orders", client=mock_client, db_path=test_db)
        assert res["success"] is False
        assert "does not exist in schema" in res["error"]
        assert mock_client.models.generate_content.call_count == 2
