# InsightFlow: Key Design Decisions & Failure Modes

This document provides a technical defense of the design choices made in InsightFlow and explains how the system handles edge cases and failure modes.

---

## 1. Key Design Decisions

### A. Why Plain Python Over LangChain or LlamaIndex?
- **Explainability**: In an academic project or technical interview, every line of code must be explainable. Third-party agent frameworks introduce opaque abstractions, nested callback systems, and heavy dependencies.
- **Auditability**: Plain Python allows exact inspection of prompts, token usage, security filters, and vector computations.
- **Minimal Footprint**: The entire core engine consists of self-contained modules under 200 lines each, adhering to clean software engineering practices.

### B. Why SQLite with URI `mode=ro`?
- **Defense in Depth**: Even if prompt injection or a bypass in the regex validator causes the LLM to generate an `UPDATE` or `DROP TABLE` statement, the SQLite C-library itself opens the database in read-only mode (`file:path?mode=ro`). Any attempted write raises a native `sqlite3.OperationalError: attempt to write a readonly database`.
- **Zero Ingestion Latency**: Running SQLite locally avoids network round-trip latency to cloud data warehouses for analytical queries on the ~100k row dataset.

### C. Why Content Hashing (SHA-256) for Vector Cache?
- **Quota Preservation**: Calling Gemini embedding models repeatedly on application restart consumes API quota.
- **Automatic Invalidation**: By hashing all markdown files in `./docs_corpus/`, InsightFlow detects document changes instantly:
  - If files are identical, pre-computed `.npz` vector matrices load in milliseconds.
  - If a file is modified or added, the hash mismatch triggers an automatic cache refresh without manual cache-clearing scripts.

### D. Why Cosine Similarity via Dot Product?
- **Mathematical Equivalence**: The cosine similarity between vectors $\mathbf{u}$ and $\mathbf{v}$ is:
  $$\cos(\theta) = \frac{\mathbf{u} \cdot \mathbf{v}}{\|\mathbf{u}\|_2 \|\mathbf{v}\|_2}$$
- When vectors are L2-normalized during embedding ($\|\mathbf{u}\| = 1, \|\mathbf{v}\| = 1$), cosine similarity simplifies to the matrix dot product $\mathbf{U} \cdot \mathbf{v}^T$.
- This avoids importing heavy vector database engines for a documentation corpus of modest size.

### E. Why Single-Statement SQL and Table Whitelisting?
- Semicolons allow multiple statement execution, which is the primary vector for SQL injection (`SELECT * FROM orders; DROP TABLE customers;`). InsightFlow prohibits internal semicolons.
- Regex validation ensures that any identifier following `FROM` or `JOIN` must correspond to a verified table or declared CTE.

### F. Why a Single Self-Repair Loop?
- Text-to-SQL LLM generations occasionally make minor SQLite dialect mistakes (e.g., using `YEAR(col)` instead of `strftime('%Y', col)` or omitting an aggregate column alias).
- Providing the original question, erroneous SQL, and error traceback back to the LLM allows it to correct syntax errors on attempt #2.
- Limiting the repair to exactly one attempt prevents infinite query-retry loops.

---

## 2. Failure Modes & Edge Cases

| Failure Mode | Root Cause | System Response / Mitigation |
| :--- | :--- | :--- |
| **SQL Syntax / Runtime Error** | LLM generates invalid SQLite dialect | Automatically triggers one self-repair attempt. If the second attempt also fails, returns `success: False` with the exact error message. |
| **Prompt Injection Attempt** | Malicious user query tries to drop or alter tables | `validate_sql` rejects queries with forbidden DDL/DML tokens or internal semicolons with `SQLValidationError`. Read-only SQLite URI blocks writes at driver level. |
| **Unknown Table Reference** | Question refers to a table not in schema | `validate_sql` checks table names against the schema whitelist and aborts before execution. |
| **Runaway Query / Lock** | Complex cross-join on large tables | SQLite progress handler callback interrupts queries that exceed `SQL_TIMEOUT_SECONDS` (default 5.0s). |
| **API Rate Limits (HTTP 429)** | Exceeding Gemini free-tier RPM limits | `retry_with_backoff` catches 429 errors and retries with exponential backoff up to `MAX_RETRIES`. |
| **Insufficient Evidence** | Question cannot be answered from data/docs | Grounded prompt instructs LLM to explicitly state: *"The available evidence does not support an answer to this question."* (no hallucination). |
| **Empty Docs Corpus** | `./docs_corpus/` has no markdown files | `retrieve_top_k` returns an empty list without raising exceptions; answer synthesizer gracefully indicates that documentation is unavailable. |
| **Unset API Key** | `GEMINI_API_KEY` missing from `.env` | Mocked unit tests continue to pass without network; live execution scripts print a clear configuration message and exit cleanly. |
