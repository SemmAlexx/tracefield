# Run the complete workbench

Use Python 3.13 and Node 26/npm 11+ on macOS or Linux. No paid service, account, API key or cloud database is required. From a fresh checkout:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements-dev.lock
cd frontend
npm ci --ignore-scripts
npm run build
cd ..
.venv/bin/python -m uvicorn tracefield.app:create_app --factory --host 127.0.0.1 --port 8890
```

Open http://127.0.0.1:8890 . The first launch creates only this repository's private `.tracefield/` workspace and three original synthetic inputs. The private finding key and control database are generated locally; never add this folder to Git. An exclusive OS file lock prevents a second owner from opening the same workspace. Stop the foreground service normally, then run the same command to resume.

`TRACEFIELD_HOME` can select a separate, dedicated empty workspace. Do not point it at another application's folder. This release creates no external database connection, filesystem crawler or directory scanner. Uploaded snapshots are copied into this workspace; their original files are not modified.

## Use it

1. Inspect the three source cards and select the snapshots to include.
2. Run inventory. The record shows which versions were read, which evidence was reused, actual candidate counts and coverage.
3. Open Findings, filter by pattern/source/decision and inspect a candidate's source and logical location. Verify context against your original source as appropriate; the web interface keeps values masked.
4. Confirm, dismiss or reopen it with a reason. Keep actual values out of notes; notes stay private and are excluded from portable reports.
5. Download JSON, CSV or standalone HTML evidence from a complete inventory.
6. Add a new version through its source card. Re-run to inspect the changed source; matching other sources can reuse their evidence.

A cancellation, failure or interruption cannot export complete coverage. Restart does not replay an interrupted run. Inspect its outcome, then start a new inventory explicitly. Retained complete run records keep their original source versions even when the source rail shows the latest upload.

## Input contract

At most 8 MiB per file, 5,000 rows, 50,000 cells, 80 columns, 8,192 characters per scalar cell and 5,000 findings per inventory. A workspace supports 30 sources. Names need 2–80 printable characters. The current interface lists the newest 100 runs; durable records remain in the local control store.

- CSV: UTF-8/BOM, unique nonempty column names, consistent row width and valid quoting. Row locations count logical data records after the header.
- JSONL: one flat scalar object per nonblank UTF-8 line. Nested arrays/objects, duplicate keys, non-finite numbers and binary cells are refused.
- SQLite: a consistent standalone snapshot in rollback-journal format. Ordinary tables need explicit primary keys. Views, generated/hidden columns, virtual/shadow tables and WAL-mode files are refused. Create a consistent export with SQLite's backup API, then ensure the exported database uses DELETE journal mode. Copying a live database file alone is not a consistency guarantee.

The UI never asks for passwords or external database credentials. Source/field names can themselves reveal sensitive information; use metadata appropriate for the destination.

## Reproduce checks

```sh
.venv/bin/ruff check tracefield scripts tests
.venv/bin/python -m pytest -q
cd frontend
npm run check
cd ..
```

The native verifier starts and tracks only its own service children on port 8894, uses original synthetic inputs and kills one exact child. It writes to a fresh ignored proof workspace and preserves previous proofs:

```sh
.venv/bin/python scripts/verify_native.py .artifacts/my-fresh-native-proof
```

Its explicit test barrier and optional cell delay are disabled in normal startup. They are not performance benchmarks. CI runs the 15 browser scenarios against a real service/SQLite workspace and a separate static viewer with the Chromium sandbox enabled. Local native UI review is recorded separately.

## Build the read-only viewer

```sh
node scripts/build-showcase.mjs
python3 -m http.server 8893 --bind 127.0.0.1 --directory .artifacts/showcase-site
```

Serve over HTTP; do not open the HTML as a file URL. This build uses committed curated synthetic receipts and disables backend changes. It contains no original source snapshots or private review notes.
