# Retail dashboard prototype
Run `python -m uvicorn insightflow.retail_app:app --host 127.0.0.1 --port 8000`, then open http://127.0.0.1:8000. Does not require Gemini credentials. Existing conversational API remains available separately.
Use the existing `insightflow.db` or load the nine Olist CSVs with `python load_data.py`.
Source: Brazilian E-Commerce Public Dataset by Olist, https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce. This run used the SQLite database supplied in the original project archive; no independent upstream checksum verified. Historical Brazilian marketplace data, currency BRL. No inventory availability data: no stockout or revenue uplift claims.
GMV = delivered item price excluding freight; AOV = GMV / distinct delivered orders with item records; operational KPIs use purchase-date cohort and customer state. Late rate uses delivered orders with both delivery timestamps. Missing category labels remain visible. Data-quality check counts scoped orders, duplicate order IDs, missing customer/delivery/estimate.
Benchmark: `python -m benchmarks.retail_benchmark`. Five sequential end-to-end SQL analytics calls, not HTTP/browser timings. Tests: `python -m unittest discover -s tests -p test_retail_unittest.py -v`.

Integrated server: `python -m uvicorn insightflow.api:app --host 127.0.0.1 --port 8000`. The dashboard is at /, API docs at /docs, and optional Gemini question answering at /ask. No Gemini key required for retail analytics. The standalone server only serves retail analytics.
Run all new tests with `python -m unittest discover -s tests -p "test_retail*.py" -v`. Browser smoke test could not run in the cloud environment because the Chromium executable was unavailable; HTTP endpoints and JavaScript syntax were checked.

Independent validation: `python -m benchmarks.validate_retail`. The supplied database passed all 24 checks, including primary-key uniqueness, item referential integrity, nonnegative prices, and independent SQL reconciliation of five KPIs across all customers, São Paulo and Rio de Janeiro.
The ingestion test uses a deliberately tiny synthetic nine-CSV fixture to verify the loader-to-dashboard workflow; it is not the source of the real Olist metrics.

## Five-minute showcase
1. Open the dashboard with all states and the full historical date range. Explain that the underlying dataset is historical Brazilian marketplace transactions, not live ShelfRadar data.
2. Show 99,441 orders, R$13,221,498.11 delivered item GMV and R$137.04 average delivered order value. These were computed from the provided SQLite database.
3. Filter to São Paulo, then Rio de Janeiro. Explain how regional demand and delivery reliability can guide prioritization. Reset the filters before discussing whole-dataset figures.
4. Review category and seller rankings, monthly trends, delivery performance and quality checks. Distinguish a descriptive signal from a causal recommendation.
5. Open /docs and demonstrate the parameterized SQL-backed retail endpoint. The optional natural-language assistant requires a configured Gemini account; do not claim live AI accuracy without evaluation.

## Verification before presenting
Run these commands from the repository root:
```sh
python -m pip install -r requirements.txt
python load_data.py
python -m unittest discover -s tests -p "test_retail*.py" -v
python -m benchmarks.validate_retail
python -m uvicorn insightflow.api:app --host 127.0.0.1 --port 8000
```
If the existing database is already present, skip the loader unless rebuilding is desired.
In a local browser, confirm the initial dashboard renders, SP/RJ filters update the metrics, resetting filters restores totals, and the layout is readable at presentation size. Do not use the AI form without an authorized API key.
