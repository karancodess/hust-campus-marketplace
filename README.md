# HUST Maimai & Zuyong — Advanced Software Engineering

Academic campus marketplace for selling, bidding and short-term renting. The application uses fictional demo credits, not real money. University enrollment is not verified.

## Run locally

Use a **fresh** extraction and database. Existing databases and files from older releases have not been migrated. Python 3.12 or 3.13 is recommended; the final local tests used 3.13.5.

```sh
cd backend
python -m venv .venv
```
Activate with `source .venv/bin/activate` on Linux/macOS, or `.venv\Scripts\activate` in Windows Command Prompt. Then:

```sh
python -m pip install -r requirements-dev.txt
python -m uvicorn app.main:app --port 8000
```

Open http://127.0.0.1:8000 and register fictional accounts. Each receives ¥500 in simulated credits. The API documentation is at http://127.0.0.1:8000/docs. The standalone interface requires no npm build. A separate React/TypeScript client is included but has not been built in the verification environment.

## Run tests and reproduce measurements

From `backend`, with the environment activated:

```sh
python -m pytest -q -W error --cov=app --cov-report=term-missing
python benchmark.py
```

The sequential benchmark writes `benchmark_raw.csv` and prints its JSON summary. The extended audit must be run against an empty, disposable database, not a populated database. On Linux/macOS:

```sh
AUDIT_DIR=$(mktemp -d)
DATABASE_URL="sqlite:///$AUDIT_DIR/audit.db" UPLOAD_DIR="$AUDIT_DIR/uploads" python extended_audit.py
```

The script writes `extended_evidence/results.json` and `extended_evidence/postgresql_sql.txt`. SQL compilation is not live PostgreSQL verification. For repeated concurrency tests run `python -m pytest -q -W error tests/test_regressions.py -k 'parallel or vs'` five times. The optional `browser_audit.py` requires Playwright, Chromium and a local server on port 8765; it records task outcomes. Chromium navigation was blocked in the verification environment.

## Final verification (30 November 2026)

- 35 automated API tests passed, with no warnings and 95% statement coverage (93% in services.py).
- Eight selected concurrency cases passed in five repeated runs (40 executions).
- 450 sequential catalog requests and 400 concurrent keyword requests completed successfully. At 1,000 listings, maximum p95 was 8.42 ms sequentially and 174.38 ms concurrently. The local target was 500 ms.
- Eight earlier targeted security checks passed again; new tests cover receipt access, upload ownership and type checks, missing token expiry, login limits and forced rollback.
- `backend/final_evidence/` contains current logs, raw data, environment versions and source hashes. `backend/historical_evidence/` contains the earlier archived results, not results of the final code.

## Implementation notes

- All sale, bidding, booking and unlisting operations share a listing lock. Wallet debits use an atomic conditional update; multi-wallet operations acquire locks in user-ID order. Sales are unique per listing. Settlement changes and ledger entries commit together.
- Uploaded photos are public, but receipts are served through an authenticated uploader-only endpoint. Receipts are not independently verified. Upload metadata records owner and purpose. Old database rows and uploaded files require migration or re-upload before use; do not copy legacy uploads into a public web directory.
- Login attempts are limited to five per account and client address per minute in process memory. This is a local safeguard, not distributed abuse protection. Tokens require subject, issue time and expiry. Use a stable unpredictable signing key of at least 32 bytes for multi-worker or persistent use.
- For the optional Docker/PostgreSQL setup, copy `.env.example` to `.env`, set strong unique secrets, then run `docker compose up --build`. Docker and live PostgreSQL execution are not verified. Never use real student data in this prototype.
- Remaining limitations: no enrollment or real payments, no formal user study, no verified React build, no complete security/dependency vulnerability audit, no production migration or load testing. No claim of full production readiness is made.
