# Tracefield

**Know what your data carries before it travels.**

An original Python data-automation workbench with a React interface. Explicitly upload CSV, JSONL or standalone SQLite snapshots, inventory candidate sensitive-data patterns, review fully masked findings and download portable evidence. Unchanged source bytes and the exact detector/adapter fingerprint can reuse retained observations.

[Recorded walkthrough](https://semmalexx.github.io/tracefield/) · [Release](https://github.com/SemmAlexx/tracefield/releases/tag/v1.0.0) · [Run locally](docs/LOCAL_SETUP.md) · [Scope](docs/SCOPE.md)

![Actual local Tracefield inventory](docs/images/inventory.jpg)

## One finished workflow

Three original synthetic inputs contain customer, supplier and service contacts. The actual first scan reads all three formats, covers 18 rows and records 33 fully masked candidate observations. A repeated scan reuses all three matching inputs and reads zero new cells. A new customer-file version changes one email and adds a row: only that source is read again, the other two are reused, and the changed finding identity requires a separate review.

The operator can confirm, dismiss or reopen a candidate with a reason. Decisions use a version check to prevent a stale browser tab overwriting a newer review. Private notes stay in the local workspace and are excluded from JSON, CSV and self-contained HTML evidence. The original inputs are never changed.

A real process-kill proof stops the Python service before complete evidence is published. Restart retains an interrupted outcome and does not replay the scan. A new explicit run can reuse already committed, valid masked observations. A corrupted cache record produces a failed run and cannot export complete coverage.

## Implemented

- Python 3.13 / FastAPI, SQLite state, React 19 / TypeScript / Vite.
- Strict input limits, format validation, immutable source versions and exact input hashes.
- CSV with UTF-8/BOM and quoted fields; flat JSONL; read-only ordinary SQLite primary-key tables.
- Transparent email/PAN-shape/labelled 12-digit-ID/labelled phone candidate rules; entire values masked.
- Source/rule/adapter-bound reuse, finding deltas and location/value-bound review decisions.
- Durable run history, cancellation, one workspace owner and interrupted-process recovery.
- Actual evidence downloads, CSV formula neutralization and escaped portable HTML.
- Loopback HTTP boundary, session/CSRF protections and bounded request bodies.

The online site is a **read-only viewer of six actual synthetic native runs**. It processes no files and hosts no backend or original input snapshots. The complete workbench runs locally without paid services.

## Verification

51 Python cases cover parsers, real SQLite reads, byte preservation, API/workflow behavior, review/version conflicts, masked exports, cache/input corruption, twenty-way admission and cancellation. The native proof passed 29 assertions using actual HTTP and SQLite, including a real SIGKILL/restart. Twelve native view/width checks are retained in [responsive evidence](docs/RESPONSIVE_VERIFICATION.json). The **Python and browser checks** workflow is the source of truth for the current 15 browser scenarios.

[Native verification](docs/NATIVE_VERIFICATION.json) · [Verification method](docs/VERIFICATION.md) · [Detector contract](docs/DETECTORS.md)

## Deliberate boundaries

Candidate patterns do not verify issued identities, ownership, complete personal-data discovery or compliance. Zero findings do not certify safety. The operator supplies consistent, standalone input snapshots; no live database/cloud state is certified. Source names and field labels are metadata and may themselves be sensitive. This is one trusted OS-local operator on macOS/Linux, not internet authentication, enterprise DLP or a production/customer deployment.

This is an original, AI-assisted portfolio product. No client engagement, revenue, security certification or undisclosed vendor integration is claimed. The project stays within Python automation, API/data workflows and React interfaces; it adds no new primary programming stack. [Case and market rationale](docs/CASE_STUDY.md).

Original code/UI/synthetic inputs are MIT. See [third-party notices](THIRD_PARTY_NOTICES.txt), [exact runtime inventory](docs/DEPENDENCY_INVENTORY.json) and hashed dependency locks. Private datasets, finding keys, control databases, environments, build outputs and toolchains are excluded from the source release.
