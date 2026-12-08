"""Evaluation harness: benchmarks routing, SQL validity, correctness, retrieval, and citations."""

import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any
from insightflow.answer import answer_question
from insightflow.config import DATABASE_PATH, DOCS_CORPUS_DIR, GEMINI_API_KEY, GEMINI_MODEL

EVAL_DIR = Path(__file__).resolve().parent
QUESTIONS_FILE = EVAL_DIR / "questions.json"
RESULTS_FILE = EVAL_DIR / "results.json"


def run_reference_sql(sql: str | None, db_path: Path = DATABASE_PATH) -> list[tuple[Any, ...]]:
    """Execute reference SQL to establish empirical gold truth."""
    if not sql:
        return []
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def check_data_correctness(actual_rows: list[dict[str, Any]], gold_rows: list[tuple[Any, ...]], answer_text: str) -> bool:
    """Compare model's SQL rows or answer text against reference SQL output."""
    if not gold_rows:
        return False
    # Check scalar match
    gold_val = gold_rows[0][0] if len(gold_rows) > 0 and len(gold_rows[0]) > 0 else None
    if gold_val is not None:
        # Check in actual rows
        if actual_rows:
            first_row_vals = list(actual_rows[0].values())
            if first_row_vals and first_row_vals[0] == gold_val:
                return True
            # Float match with tolerance
            if isinstance(gold_val, (int, float)) and isinstance(first_row_vals[0], (int, float)):
                if abs(float(gold_val) - float(first_row_vals[0])) < 0.1:
                    return True
        # Check in text
        str_val = f"{gold_val:,}" if isinstance(gold_val, int) else str(gold_val)
        if str_val in answer_text or str(gold_val) in answer_text:
            return True
    return False


def check_citation_validity(answer_text: str, retrieved_sources: list[dict[str, Any]]) -> bool:
    """Verify that [chunk_id] citations in answer exist in retrieved sources."""
    cited_ids = re.findall(r"\[([a-zA-Z0-9_\-]+_c\d{3})\]", answer_text)
    if not cited_ids:
        # If no citation was made, check if doc sources were provided
        return len(retrieved_sources) == 0
    available_ids = {s["chunk_id"] for s in retrieved_sources}
    return all(cid in available_ids for cid in cited_ids)


def run_evaluation(limit: int | None = None, client: Any = None) -> dict[str, Any]:
    """Execute benchmark across questions and return empirical results."""
    with open(QUESTIONS_FILE, "r", encoding="utf-8") as f:
        questions: list[dict[str, Any]] = json.load(f)

    if limit:
        questions = questions[:limit]

    details: list[dict[str, Any]] = []
    route_matches = 0
    sql_attempts = 0
    sql_valid = 0
    data_correct = 0
    data_attempts = 0
    retrieval_hits = 0
    retrieval_attempts = 0
    citation_valid_count = 0
    citation_attempts = 0

    print(f"\nRunning InsightFlow Evaluation on {len(questions)} benchmark questions...\n")

    for q in questions:
        qid = q["id"]
        text = q["question"]
        exp_route = q["expected_route"]
        ref_sql = q.get("reference_sql")
        exp_doc = q.get("expected_doc")

        # Run system pipeline
        t0 = time.time()
        res = answer_question(text, client=client)
        latency = round(time.time() - t0, 2)

        pred_route = res["route"]
        route_match = (pred_route == exp_route)
        if route_match:
            route_matches += 1

        gold_rows = run_reference_sql(ref_sql) if ref_sql else []

        # SQL Validity & Data Correctness
        is_sql_valid = False
        is_correct = False
        if exp_route in ("data", "both"):
            sql_attempts += 1
            data_attempts += 1
            if res.get("sql"):
                is_sql_valid = True
                sql_valid += 1
                is_correct = check_data_correctness(res.get("rows_preview", []), gold_rows, res["answer"])
                if is_correct:
                    data_correct += 1

        # Retrieval Hit Rate
        hit = False
        if exp_doc:
            retrieval_attempts += 1
            retrieved_docs = [s["doc"] for s in res.get("sources", [])]
            hit = (exp_doc in retrieved_docs)
            if hit:
                retrieval_hits += 1

        # Citation Validity
        cit_valid = False
        if exp_route in ("docs", "both"):
            citation_attempts += 1
            cit_valid = check_citation_validity(res["answer"], res.get("sources", []))
            if cit_valid:
                citation_valid_count += 1

        details.append({
            "id": qid,
            "question": text,
            "expected_route": exp_route,
            "predicted_route": pred_route,
            "route_match": route_match,
            "sql_generated": res.get("sql"),
            "sql_valid": is_sql_valid,
            "data_correct": is_correct,
            "expected_doc": exp_doc,
            "retrieval_hit": hit,
            "citation_valid": cit_valid,
            "latency_sec": latency,
            "answer": res["answer"],
        })
        print(f"[{qid:02d}/30] Route: {pred_route:5s} ({'OK' if route_match else 'FAIL'}) | SQL: {'OK' if is_sql_valid else '-':4s} | Correct: {'YES' if is_correct else '-':3s} | Hit: {'YES' if hit else '-':3s}")

    summary = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": GEMINI_MODEL,
        "total_questions": len(questions),
        "routing_accuracy": round(route_matches / len(questions), 4) if questions else 0.0,
        "sql_validity_rate": round(sql_valid / sql_attempts, 4) if sql_attempts else 0.0,
        "data_answer_correctness": round(data_correct / data_attempts, 4) if data_attempts else 0.0,
        "retrieval_hit_rate": round(retrieval_hits / retrieval_attempts, 4) if retrieval_attempts else 0.0,
        "citation_validity": round(citation_valid_count / citation_attempts, 4) if citation_attempts else 0.0,
    }

    results = {"summary": summary, "details": details}
    with open(RESULTS_FILE, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print_summary_table(summary)
    return results


def print_summary_table(s: dict[str, Any]) -> None:
    """Print ASCII report table of actual evaluation metrics."""
    print("\n" + "=" * 65)
    print(f"INSIGHTFLOW BENCHMARK RESULTS (Model: {s.get('model')})")
    print(f"Timestamp: {s.get('timestamp')} | Evaluated: {s.get('total_questions')} questions")
    print("=" * 65)
    print(f"{'Metric':<32} | {'Actual Score':<12} | {'Percentage':<10}")
    print("-" * 65)
    print(f"{'Routing Accuracy':<32} | {s['routing_accuracy']:<12.4f} | {s['routing_accuracy']*100:.1f}%")
    print(f"{'SQL Validity Rate':<32} | {s['sql_validity_rate']:<12.4f} | {s['sql_validity_rate']*100:.1f}%")
    print(f"{'Data Answer Correctness':<32} | {s['data_answer_correctness']:<12.4f} | {s['data_answer_correctness']*100:.1f}%")
    print(f"{'Retrieval Hit Rate (Top-3)':<32} | {s['retrieval_hit_rate']:<12.4f} | {s['retrieval_hit_rate']*100:.1f}%")
    print(f"{'Citation Validity':<32} | {s['citation_validity']:<12.4f} | {s['citation_validity']*100:.1f}%")
    print("=" * 65)
    print(f"Detailed logs saved to: {RESULTS_FILE}\n")


if __name__ == "__main__":
    if not GEMINI_API_KEY:
        print("\n[Notice] GEMINI_API_KEY is not set in .env.")
        print("To run the live evaluation against Gemini API, add your key to .env:")
        print("  GEMINI_API_KEY=your_key_here\n")
        print("Then run: python -m eval.runner\n")
        sys.exit(0)

    run_evaluation()
