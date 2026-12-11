# Verification

51 Python cases cover the actual CSV/JSONL/SQLite readers, malformed/oversized/unsupported inputs, quoted UTF-8 CSV, numeric overflow, WAL snapshots, primary-key requirements, source byte preservation, masked cache/export data, review/source version conflicts, input/cache corruption, twenty concurrent admission contenders, workspace ownership, restart interruption, cancellation and HTTP request boundaries.

These tests use actual SQLite and the ASGI application; no mock database is substituted. The installed Starlette test adapter emits one development-only deprecation warning for httpx. Native verification separately exercises a real uvicorn HTTP process.

The native verifier passed 29 assertions with actual synthetic uploaded snapshots and real HTTP downloads. It changes one source version and proves that only that file is read again; the other two reuse matching evidence. A test-only barrier stops an owned child immediately before publishing complete coverage. A real SIGKILL followed by a new process yields an interrupted run, no automatic replay and unchanged complete receipts. A later explicit run can reuse valid committed masked observations. Byte-corrupting a specifically active cache entry yields a failed, nonexportable inventory.

`NATIVE_VERIFICATION.json` records the assertions, runtime and native crash case. `showcase/` contains six actual synthetic native runs: original scan, exact reuse, one-file change, real interruption, explicit post-restart run and cache-integrity failure. Four complete runs have actual downloaded JSON/CSV/HTML evidence. Failed/interrupted records do not acquire complete exports.

The `Python and browser checks` workflow runs 15 actual Chromium scenarios against the built frontend, real Python service and SQLite workspace. It covers import/version/review/filter/history/cancellation/download/boundary flows and three views at four widths with an 80-character source name. The browser sandbox is enabled; retries are zero. Local native review additionally retained twelve view/width observations and actual masked review/reuse behavior.

Before publication, filtered source, Git history and static exports are scanned for secrets. Release preparation compares every source ZIP entry with Git bytes; the live viewer and release assets are downloaded and byte-verified. Private input files, keys, control databases, proof workspaces, environments and builds are excluded. This verifies the documented local workflow, not production security, compliance or customer use.
