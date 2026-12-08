# InsightFlow System Architecture

InsightFlow is an explainable, lightweight AI system that answers natural language questions over the Olist Brazilian E-Commerce dataset using:
1. **Text-to-SQL Engine**: Generates and executes read-only SQL queries against a local SQLite database.
2. **Documentation RAG**: Retrieves relevant policy, schema, and metric explanations from markdown documentation using vector embeddings and cosine similarity.
3. **Intent Router & Grounded Synthesizer**: Determines question intent, fetches corresponding evidence, and generates answers strictly grounded in the retrieved sources with citations.

---

## High-Level Architecture Diagram

```
                        User Question
                              │
                              ▼
                      ┌───────────────┐
                      │   router.py   │  (Classifies as 'data', 'docs', or 'both')
                      └───────┬───────┘
            ┌─────────────────┼─────────────────┐
            │                 │                 │
      [Route: 'data']   [Route: 'both']   [Route: 'docs']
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
                      │   answer.py   │  (Synthesizes evidence with citations)
                      └───────┬───────┘
                              ▼
                       Structured JSON
               {answer, route, sql, rows, sources}
```

---

## Module-by-Module Walkthrough

### 1. `insightflow/config.py`
- **Purpose**: Centralized configuration management and resilience logic.
- **Key Concepts**:
  - Uses `python-dotenv` to read environment variables (`GEMINI_API_KEY`, `GEMINI_MODEL`, `DATABASE_PATH`).
  - Defines limits: `SQL_ROW_LIMIT` (default 50), `SQL_TIMEOUT_SECONDS` (default 5.0s).
  - Implements `retry_with_backoff`: A decorator/wrapper that retries transient HTTP 429 rate limits with exponential backoff ($1.0\text{s}, 2.0\text{s}, 4.0\text{s}$) to safeguard free-tier quota.

### 2. `insightflow/load_data.py`
- **Purpose**: Ingestion of raw CSV files into an indexed SQLite database.
- **Key Concepts**:
  - Scans `./data/*.csv`, reading files with pandas using `encoding="utf-8-sig"` to cleanly strip byte-order marks (BOM).
  - Renames raw filenames into clean canonical table names (`orders`, `order_items`, `customers`, `products`, `sellers`, `order_payments`, `order_reviews`, `geolocation`).
  - Creates compatibility views (e.g. `CREATE VIEW olist_orders AS SELECT * FROM orders;`) so that queries using either prefix work seamlessly.
  - Builds B-Tree indexes on join foreign keys (`order_id`, `customer_id`, `product_id`, `seller_id`) to accelerate query execution across the 100k+ rows.

### 3. `insightflow/schema.py`
- **Purpose**: Dynamic schema inspection and prompt generation.
- **Key Concepts**:
  - Queries `PRAGMA table_info(table_name)` from SQLite to discover column names and types dynamically without hardcoding.
  - Formats an LLM-friendly schema block containing explicit foreign-key hints (`orders.customer_id = customers.customer_id`) and status domain rules (`orders.order_status: 'delivered', 'canceled'`).
  - Caches the schema string in memory to eliminate repeated disk reads.

### 4. `insightflow/sql_tool.py`
- **Purpose**: Secure text-to-SQL translation, strict security validation, and execution.
- **Key Concepts**:
  - **Read-Only SQLite**: Database connections use URI mode `file:path?mode=ro`. The SQLite engine physically disallows any write, create, or update operations at the OS driver level.
  - **Single Statement Enforcement**: Queries must not contain internal semicolons, preventing SQL injection attacks (e.g., `SELECT 1; DROP TABLE orders`).
  - **Read-Only Whitelist**: Only statements beginning with `SELECT` or `WITH` are allowed. Standalone DDL/DML tokens (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `PRAGMA`, etc.) are blocked.
  - **Schema Whitelist**: All table identifiers following `FROM` or `JOIN` must exist in the database schema or active Common Table Expressions (CTEs).
  - **Row Limit Enforcement**: Inspects the query for `LIMIT`; if absent, injects `LIMIT 50`. If an excessive limit is supplied, it is clamped down to 50.
  - **Query Timeout**: Registers a progress handler via `conn.set_progress_handler` that halts long-running queries if execution exceeds the timeout limit.
  - **Self-Repair Loop**: If SQL syntax or execution fails on the first attempt, the error message and query are fed back to Gemini for one repair attempt.

### 5. `insightflow/rag.py`
- **Purpose**: Markdown document chunking, disk-cached vector embeddings, and similarity search.
- **Key Concepts**:
  - **Header & Paragraph Chunking**: Splits markdown documents into semantic chunks along `#` headers and paragraph boundaries, maintaining contextual titles.
  - **Deterministic Chunk IDs**: Each chunk receives a stable ID (`{filename}_c{index:03d}`, e.g., `dataset_overview_c001`).
  - **Embedding Cache on Disk**: Computes a SHA-256 fingerprint across all markdown files. Pre-computed embeddings and chunk metadata are saved to `insightflow/embeddings_cache/chunks_embeddings.npz`. If document files are not modified, subsequent starts load vectors instantly from disk with zero API cost.
  - **Cosine Similarity**: Vector representations are L2-normalized upon creation. Cosine similarity against the query vector is computed via dot products:
    $$\text{Cosine Similarity} = \mathbf{V}_{query} \cdot \mathbf{V}_{chunk}^T$$

### 6. `insightflow/router.py`
- **Purpose**: Intent classification for incoming questions.
- **Key Concepts**:
  - Directs questions to:
    - `'data'`: Needs database records, counts, aggregations.
    - `'docs'`: Needs policy definitions, column explanations, metric formulas.
    - `'both'`: Needs a definition or rule applied to database metrics.
  - Uses defensive fallback: if the output is ambiguous, defaults to `'both'` so that no relevant evidence is omitted.

### 7. `insightflow/answer.py`
- **Purpose**: Grounded answer synthesis and source citation.
- **Key Concepts**:
  - Coordinates evidence retrieval based on the assigned route.
  - Formats a compact preview of the first 5 SQL result rows.
  - Injects strict anti-hallucination instructions into the prompt: if the retrieved evidence or SQL results do not support an answer, the model must explicitly state that the evidence does not support an answer.
  - Requires citations in the format `[chunk_id]` when referencing documentation facts.
  - Returns a predictable JSON dictionary matching the required schema.

### 8. `insightflow/api.py` & `insightflow/ask.py`
- **Purpose**: User-facing interfaces (REST API and CLI).
- **Key Concepts**:
  - `api.py`: FastAPI application providing `GET /health` and `POST /ask`.
  - `ask.py`: Terminal CLI entrypoint supporting human-readable output cards or `--json` flags.

### 9. `eval/runner.py`
- **Purpose**: Empirical benchmark harness across 30 questions.
- **Key Concepts**:
  - Runs hand-written reference SQL queries against the local SQLite database to establish the real gold answer for comparison.
  - Evaluates 5 separate metrics: Routing Accuracy, SQL Validity Rate, Data Answer Correctness, Retrieval Hit Rate (Top-3), and Citation Validity.
  - Logs actual run details to `eval/results.json`.
