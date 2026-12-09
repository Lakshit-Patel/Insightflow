"""Unit tests for the evaluation harness (all mocked, zero network)."""

import json
import sqlite3
from functools import partial
from unittest.mock import MagicMock, patch
import pytest
from eval.runner import (
    check_citation_validity,
    check_data_correctness,
    run_evaluation,
    run_reference_sql,
)


@pytest.fixture
def reference_db(tmp_path):
    """Self-contained reference data; no local production database required."""
    path = tmp_path / "reference.db"
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE orders (order_id INTEGER PRIMARY KEY)")
        conn.executemany("INSERT INTO orders VALUES (?)", [(1,), (2,), (3,)])
        conn.commit()
    finally:
        conn.close()
    return path


def test_run_reference_sql(reference_db):
    res = run_reference_sql("SELECT COUNT(*) FROM orders;", db_path=reference_db)
    assert len(res) == 1
    assert res[0][0] == 3

    res_empty = run_reference_sql(None)
    assert res_empty == []


def test_check_data_correctness():
    gold = [(99441,)]
    # Exact row match
    assert check_data_correctness([{"count": 99441}], gold, "Count is 99441") is True
    # In text match
    assert check_data_correctness([], gold, "Total number of orders: 99,441.") is True
    # Float tolerance match
    assert check_data_correctness([{"avg": 19.988}], [(19.99,)], "19.99") is True
    # Mismatch
    assert check_data_correctness([{"count": 500}], gold, "Wrong answer 500") is False


def test_check_citation_validity():
    sources = [
        {"doc": "overview.md", "chunk_id": "overview_c001", "snippet": "..."},
        {"doc": "metrics.md", "chunk_id": "metrics_c002", "snippet": "..."},
    ]
    # Valid citations matching sources
    assert check_citation_validity("According to [overview_c001] and [metrics_c002].", sources) is True
    # Hallucinated chunk id
    assert check_citation_validity("Fake source [unknown_c999].", sources) is False
    # No citations when sources were retrieved
    assert check_citation_validity("No citation in text.", sources) is False
    # No citations when no sources retrieved
    assert check_citation_validity("No sources needed.", []) is True


@patch("eval.runner.answer_question")
def test_run_evaluation_mocked(mock_answer, tmp_path, monkeypatch, reference_db):
    monkeypatch.setattr("eval.runner.run_reference_sql", partial(run_reference_sql, db_path=reference_db))
    # Mock answer_question to return mock result
    mock_answer.return_value = {
        "answer": "There are 3 orders in the database.",
        "route": "data",
        "sql": "SELECT COUNT(*) FROM orders LIMIT 50;",
        "rows_preview": [{"count": 3}],
        "sources": [],
    }

    test_results_path = tmp_path / "results.json"
    monkeypatch.setattr("eval.runner.RESULTS_FILE", test_results_path)

    results = run_evaluation(limit=1)
    assert "summary" in results
    assert results["summary"]["total_questions"] == 1
    assert results["summary"]["routing_accuracy"] == 1.0
    assert results["summary"]["sql_validity_rate"] == 1.0
    assert results["summary"]["data_answer_correctness"] == 1.0
    assert test_results_path.exists()
