"""Unit and integration tests for Phase 3 (router, answer synthesis, API, and CLI). All mocked, zero network."""

import json
from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient
from insightflow.answer import answer_question, format_rows_preview, synthesize_answer
from insightflow.api import app
from insightflow.ask import main as cli_main
from insightflow.router import classify_route, parse_route_response


class TestRouter:
    def test_parse_route_response_variations(self):
        assert parse_route_response("data") == "data"
        assert parse_route_response("DOCS") == "docs"
        assert parse_route_response("both.") == "both"
        assert parse_route_response("Route: data\n") == "data"
        assert parse_route_response("unclear garbage") == "both"  # Default fallback

    def test_classify_route_mocked(self):
        mock_client = MagicMock()
        mock_resp = MagicMock()
        mock_resp.text = "data"
        mock_client.models.generate_content.return_value = mock_resp

        route = classify_route("How many orders were placed?", client=mock_client)
        assert route == "data"
        assert mock_client.models.generate_content.call_count == 1


class TestAnswerSynthesis:
    def test_format_rows_preview(self):
        cols = ["order_id", "status"]
        rows = [("o1", "delivered"), ("o2", "shipped"), ("o3", "canceled")]
        preview = format_rows_preview(cols, rows, max_preview=2)
        assert len(preview) == 2
        assert preview[0] == {"order_id": "o1", "status": "delivered"}
        assert preview[1] == {"order_id": "o2", "status": "shipped"}

    def test_synthesize_answer_mocked(self):
        mock_client = MagicMock()
        mock_resp = MagicMock()
        mock_resp.text = "There were 99,441 delivered orders."
        mock_client.models.generate_content.return_value = mock_resp

        sql_result = {
            "success": True,
            "sql": "SELECT COUNT(*) FROM orders",
            "columns": ["count"],
            "rows": [(99441,)],
        }
        ans = synthesize_answer(
            question="How many orders were delivered?",
            route="data",
            sql_result=sql_result,
            doc_sources=[],
            client=mock_client,
        )
        assert "99,441" in ans

    @patch("insightflow.answer.run_sql_tool")
    @patch("insightflow.answer.retrieve_top_k")
    def test_answer_question_data_route(self, mock_rag, mock_sql):
        mock_sql.return_value = {
            "success": True,
            "sql": "SELECT COUNT(*) FROM orders LIMIT 50",
            "columns": ["count"],
            "rows": [(100,)],
            "error": None,
        }
        mock_client = MagicMock()
        mock_resp = MagicMock()
        mock_resp.text = "Total count is 100."
        mock_client.models.generate_content.return_value = mock_resp

        result = answer_question(
            "Count orders",
            route="data",
            client=mock_client,
        )
        assert result["route"] == "data"
        assert result["sql"] == "SELECT COUNT(*) FROM orders LIMIT 50"
        assert result["rows_preview"] == [{"count": 100}]
        assert result["sources"] == []
        assert mock_sql.call_count == 1
        assert mock_rag.call_count == 0

    @patch("insightflow.answer.run_sql_tool")
    @patch("insightflow.answer.retrieve_top_k")
    def test_answer_question_docs_route(self, mock_rag, mock_sql):
        mock_rag.return_value = [
            {"doc": "metrics.md", "chunk_id": "metrics_c001", "snippet": "AOV definition."}
        ]
        mock_client = MagicMock()
        mock_resp = MagicMock()
        mock_resp.text = "AOV stands for Average Order Value [metrics_c001]."
        mock_client.models.generate_content.return_value = mock_resp

        result = answer_question(
            "What is AOV?",
            route="docs",
            client=mock_client,
        )
        assert result["route"] == "docs"
        assert result["sql"] is None
        assert len(result["sources"]) == 1
        assert result["sources"][0]["chunk_id"] == "metrics_c001"
        assert mock_sql.call_count == 0
        assert mock_rag.call_count == 1


class TestApi:
    @pytest.fixture
    def client(self):
        return TestClient(app)

    def test_health_endpoint(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "version" in data
        assert "database" in data

    @patch("insightflow.api.answer_question")
    def test_ask_endpoint_success(self, mock_answer, client):
        mock_answer.return_value = {
            "answer": "There are 5 payment types.",
            "route": "docs",
            "sql": None,
            "rows_preview": [],
            "sources": [{"doc": "overview.md", "chunk_id": "c1", "snippet": "..."}],
        }
        payload = {"question": "What payment types are accepted?"}
        resp = client.post("/ask", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["answer"] == "There are 5 payment types."
        assert data["route"] == "docs"
        assert len(data["sources"]) == 1

    def test_ask_endpoint_invalid_payload(self, client):
        # Empty question should fail validation
        resp = client.post("/ask", json={"question": ""})
        assert resp.status_code == 422


class TestCli:
    @patch("insightflow.ask.answer_question")
    def test_cli_json_output(self, mock_answer, capsys, monkeypatch):
        mock_answer.return_value = {
            "answer": "CLI answer test",
            "route": "data",
            "sql": "SELECT 1",
            "rows_preview": [{"val": 1}],
            "sources": [],
        }
        monkeypatch.setattr("sys.argv", ["insightflow.ask", "test question", "--json"])
        cli_main()
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert data["answer"] == "CLI answer test"
        assert data["route"] == "data"
