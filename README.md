# InsightFlow

InsightFlow is a lightweight, fully explainable analytical system that answers natural language questions over the Brazilian E-Commerce public dataset (Olist). It integrates:
1. **Safe Text-to-SQL Engine**: Translates natural language questions to read-only SQLite queries with security verification, query limits, execution timeouts, and an automatic repair loop.
2. **Documentation RAG**: Chunks and indexes local documentation markdown files, caches vector embeddings on disk, and retrieves relevant chunks via cosine similarity.
3. **Intent Router & Grounded Synthesizer**: Classifies queries into `'data'`, `'docs'`, or `'both'`, and generates concise answers strictly grounded in retrieved evidence with `[chunk_id]` citations.

Built with plain Python, SQLite, pandas, numpy, and Google Gemini via the official `google-genai` SDK. **No heavy orchestration frameworks (LangChain / LlamaIndex)** are used, ensuring full auditability and explainability.

---

## Architecture Overview

```
                         Natural Language Question
                                    │
                                    ▼
                            ┌───────────────┐
                            │   router.py   │
                            └───────┬───────┘
                  ┌─────────────────┼─────────────────┐
                  │                 │                 │
            [Route: data]     [Route: both]     [Route: docs]
                  │                 │                 │
                  ▼                 ▼                 ▼
           ┌─────────────┐   ┌─────────────┐   ┌─────────────┐
           │ sql_tool.py │   │ sql_tool.py │   │   rag.py    │
           │             │   │      +      │   │             │
           │  (SQLite)   │   │   rag.py    │   │ (Docs RAG)  │
           └──────┬──────┘   └──────┬──────┘   └──────┬──────┘
                  │                 │                 │
                  └─────────────────┼─────────────────┘
                                    ▼
                            ┌───────────────┐
                            │   answer.py   │
                            └───────┬───────┘
                                    ▼
                             Structured JSON
```

For detailed explanations of every module, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/INTERVIEW_NOTES.md](docs/INTERVIEW_NOTES.md).

---

## Quickstart & How to Run

### 1. Environment Setup
```powershell
# Create project-local virtual environment
python -m venv .venv

# Activate virtual environment (Windows PowerShell)
.\.venv\Scripts\Activate.ps1

# Install required dependencies
pip install -r requirements.txt

# Configure your environment variables
cp .env.example .env
```
Add your Gemini API key in `.env`:
```ini
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash
GEMINI_EMBEDDING_MODEL=text-embedding-004
DATABASE_PATH=insightflow.db
```

### 2. Ingest Dataset into SQLite
Place the Olist CSV files into `./data/` and execute:
```powershell
python load_data.py
```
This parses all 9 CSV files, populates `insightflow.db`, establishes canonical table names and compatibility views, creates B-Tree indexes on join keys, and outputs table row counts.

### 3. Run Unit Tests (100% Mocked, No Network)
```powershell
pytest -v
```
All 40 unit tests run with zero external network calls in ~3 seconds.

### 4. Start the FastAPI REST API
```powershell
uvicorn insightflow.api:app --host 127.0.0.1 --port 8000 --reload
```
- Health Check: `curl http://127.0.0.1:8000/health`
- Ask a Question:
  ```powershell
  curl -X POST http://127.0.0.1:8000/ask `
    -H "Content-Type: application/json" `
    -d '{"question": "How many orders were delivered in total?"}'
  ```

### 5. Run the Command-Line Interface (CLI)
```powershell
python -m insightflow.ask "How many orders were delivered in total?"

# Or request structured JSON output:
python -m insightflow.ask "What payment methods are supported?" --json
```

### 6. Run the Evaluation Benchmark
```powershell
python -m eval.runner
```

---

## Measured Evaluation Benchmark

The evaluation suite evaluates 30 calibrated test questions across 5 empirical metrics:
1. **Routing Accuracy**: Correct intent assignment (`data`, `docs`, `both`).
2. **SQL Validity Rate**: Percentage of queries executing cleanly on SQLite.
3. **Data Answer Correctness**: Exact match / numerical equivalence against empirical reference SQL results.
4. **Retrieval Hit Rate**: Presence of the expected documentation chunk in top-$k$ retrieved chunks.
5. **Citation Validity**: Verification that all citations in the answer correspond to actual retrieved chunk IDs.

| Metric | Target | Measured result (9 Dec 2026) |
| :--- | :--- | :--- |
| Routing Accuracy | 90% | **100% (30/30)** |
| SQL Validity Rate | 95% | **100% (20/20)** |
| Data Answer Correctness | 85% | **90% (18/20)** |
| Retrieval Hit Rate (Top-3) | 80% | **100% (15/15)** |
| Citation Validity | 100% | **86.7% (13/15)** |

Measured with `gemini-3.5-flash-lite` and `gemini-embedding-001` after populating the documentation corpus. This is a 30-question development benchmark, not a held-out evaluation or a measure of overall answer accuracy. Citation validity checks retrieved chunk IDs, not factual entailment. Full per-question output: [eval/results.json](eval/results.json).

To reproduce, set `GEMINI_API_KEY` and `GEMINI_EMBEDDING_MODEL=gemini-embedding-001` in your local `.env` and run `python -m eval.runner`. The recorded run used a 5-second pause before API calls to manage rate limits.

---

## Project Structure

```
Insight/
├── data/                               # Olist Brazilian E-Commerce CSV files
├── docs/
│   ├── ARCHITECTURE.md                 # In-depth module explanations
│   └── INTERVIEW_NOTES.md              # Technical decisions and failure modes
├── docs_corpus/                        # Markdown documentation corpus
├── eval/
│   ├── questions.json                  # 30 benchmark questions + reference SQL
│   ├── results.json                    # Benchmark results log
│   └── runner.py                       # Evaluation benchmark runner
├── insightflow/
│   ├── __init__.py
│   ├── answer.py                       # Evidence synthesis with citations
│   ├── api.py                          # FastAPI application (GET /health, POST /ask)
│   ├── ask.py                          # CLI query tool
│   ├── config.py                       # Settings and retry logic
│   ├── load_data.py                    # SQLite ingestion and indexing
│   ├── rag.py                          # Document chunking, caching, retrieval
│   ├── router.py                       # Intent classification ('data'|'docs'|'both')
│   ├── schema.py                       # Compact dynamic schema generator
│   └── sql_tool.py                     # Safe Text-to-SQL engine
├── tests/
│   ├── test_eval.py                    # Evaluator unit tests
│   ├── test_phase3.py                  # Router, Answer, API, and CLI tests
│   ├── test_rag.py                     # Chunking and vector search tests
│   └── test_sql_tool.py                # SQL security validator tests
├── .env.example
├── .gitignore
├── load_data.py                        # Root ingestion entrypoint
├── pytest.ini
├── requirements.txt
└── README.md
```

---

## Limitations

1. **Read-Only SQLite Dialect**:
   - The database driver strictly enforces `mode=ro`. InsightFlow intentionally rejects non-SELECT/WITH statements, transactional DDL, or database updates.
2. **Deterministic Table Whitelisting**:
   - The SQL validator inspects table references using regex against verified schema tables. Extremely exotic SQL constructs or unaliased nested subqueries may occasionally trigger the validator, leading to the self-repair loop.
3. **No Speculative Extrapolation (Anti-Hallucination)**:
   - When documentation is missing or a query yields zero rows, the synthesizer is constrained to state that evidence does not support an answer rather than guessing plausible answers.
4. **Token Context & Free-Tier Quota**:
   - Schema prompts and rows previews are deliberately truncated to the first 50 rows. High query volumes against Gemini free-tier endpoints may encounter rate limits, which are mitigated by `retry_with_backoff` and embedding caching.
