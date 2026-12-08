"""Answer synthesis module: combines SQL data and RAG documentation to generate grounded answers."""

import json
from pathlib import Path
from typing import Any
from google import genai
from insightflow.config import (
    DATABASE_PATH,
    DOCS_CORPUS_DIR,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    retry_with_backoff,
)
from insightflow.rag import retrieve_top_k
from insightflow.router import RouteType, classify_route
from insightflow.sql_tool import run_sql_tool


ANSWER_SYNTHESIS_PROMPT = """You are InsightFlow, an analytical assistant for Brazilian E-Commerce.
Synthesize a concise, factually grounded answer to the user's question using ONLY the provided evidence.

CRITICAL RULES:
1. Cite documentation chunks using '[chunk_id]' whenever referencing documentation facts.
2. If the SQL query failed or returned no rows, explain clearly based on the provided error/rows.
3. If the provided evidence does not support an answer, explicitly say:
   "The available evidence does not support an answer to this question."
   Do NOT guess, fabricate, or assume facts outside the provided evidence.
4. Keep the answer direct and analytical.

User Question: {question}
Route: {route}

=== EVIDENCE ===
{evidence_text}
================

Final Answer:"""


def format_rows_preview(columns: list[str], rows: list[tuple[Any, ...]], max_preview: int = 5) -> list[dict[str, Any]]:
    """Format the first few rows of a SQL result into a list of dictionaries for preview."""
    if not columns or not rows:
        return []
    preview = []
    for row in rows[:max_preview]:
        preview.append(dict(zip(columns, row)))
    return preview


def synthesize_answer(
    question: str,
    route: RouteType,
    sql_result: dict[str, Any] | None,
    doc_sources: list[dict[str, Any]],
    client: genai.Client | None = None,
    model: str = GEMINI_MODEL,
) -> str:
    """Invoke LLM to synthesize final grounded answer from gathered SQL/docs evidence."""
    evidence_parts: list[str] = []

    if sql_result:
        evidence_parts.append(f"[SQL Executed]: {sql_result.get('sql', 'None')}")
        if sql_result.get("success"):
            cols = sql_result.get("columns", [])
            rows = sql_result.get("rows", [])
            evidence_parts.append(f"[SQL Result Columns]: {cols}")
            evidence_parts.append(f"[SQL Result Count]: {len(rows)} rows")
            preview_rows = rows[:10]
            evidence_parts.append(f"[SQL Rows Preview]: {preview_rows}")
        else:
            evidence_parts.append(f"[SQL Error]: {sql_result.get('error', 'Execution error')}")

    if doc_sources:
        evidence_parts.append("[Documentation Chunks]:")
        for s in doc_sources:
            evidence_parts.append(f"Source [{s['chunk_id']}] (from {s['doc']}):\n{s['snippet']}\n")

    if not evidence_parts:
        evidence_parts.append("No SQL results or documentation chunks available.")

    evidence_text = "\n".join(evidence_parts)
    prompt = ANSWER_SYNTHESIS_PROMPT.format(
        question=question,
        route=route,
        evidence_text=evidence_text,
    )

    if client is None:
        client = genai.Client(api_key=GEMINI_API_KEY)

    response = retry_with_backoff(
        client.models.generate_content,
        model=model,
        contents=prompt,
    )
    return response.text.strip()


def answer_question(
    question: str,
    route: RouteType | None = None,
    client: genai.Client | None = None,
    db_path: Path = DATABASE_PATH,
    docs_dir: Path = DOCS_CORPUS_DIR,
) -> dict[str, Any]:
    """
    End-to-end question answering pipeline:
    1. Route question ('data', 'docs', 'both')
    2. Query SQL and/or retrieve RAG docs
    3. Synthesize grounded answer with citations
    Returns schema: {answer, route, sql, rows_preview, sources}
    """
    if route is None:
        route = classify_route(question, client=client)

    sql_result: dict[str, Any] | None = None
    sources: list[dict[str, Any]] = []

    # 1. Fetch SQL data if routed to data or both
    if route in ("data", "both"):
        sql_result = run_sql_tool(question, client=client, db_path=db_path)

    # 2. Retrieve documentation chunks if routed to docs or both
    if route in ("docs", "both"):
        retrieved = retrieve_top_k(question, top_k=3, docs_dir=docs_dir, client=client)
        sources = [
            {"doc": r["doc"], "chunk_id": r["chunk_id"], "snippet": r["snippet"]}
            for r in retrieved
        ]

    # 3. Synthesize grounded answer
    final_answer = synthesize_answer(
        question=question,
        route=route,
        sql_result=sql_result,
        doc_sources=sources,
        client=client,
    )

    sql_query = sql_result.get("sql") if sql_result else None
    rows_preview = []
    if sql_result and sql_result.get("success"):
        rows_preview = format_rows_preview(sql_result.get("columns", []), sql_result.get("rows", []))

    return {
        "answer": final_answer,
        "route": route,
        "sql": sql_query,
        "rows_preview": rows_preview,
        "sources": sources,
    }
