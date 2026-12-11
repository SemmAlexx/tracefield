# Tracefield 1.0 scope

An original, AI-assisted local data-discovery workbench. Python/FastAPI and SQLite backend with a React/TypeScript UI. A trusted local operator explicitly uploads CSV, JSONL or SQLite snapshots, runs a bounded pattern inventory, reviews masked findings and downloads metadata-only evidence. A repeated scan can reuse an identical source/rule/adapter fingerprint; changed inputs are scanned again. Reports preserve the exact source-version and detector contract.

The release is finished only within this explicit boundary: uploaded local snapshots, one OS-local operator, macOS/Linux, limited file/row/cell sizes and the documented detector rules. No filesystem crawling, cloud/object-store access, remote databases, vendor credentials, external AI service or paid hosting. Existing source files and V5 are not modified.

Findings are candidate patterns, not verified identities, account ownership or a complete personal-data inventory. Aadhaar-shaped values additionally require a labelled field; no UIDAI or PAN verification is performed. False positives and false negatives remain possible. A report with zero findings does not certify a file as safe or compliant. This is not enterprise DLP, a security certification, a legal determination or a production/customer deployment.

Raw uploaded cell values remain in private local input files; findings and exported reports contain masked observations and fingerprints. User-supplied names/headers and review notes can themselves be sensitive: keep them appropriate for their destination. No original input download is exposed by the public viewer. No raw user datasets or private workspace files are published.

The online walkthrough uses curated actual synthetic local receipts and is read-only. The complete backend runs locally. The original source/UI/synthetic inputs are MIT; third-party terms remain separate. Publication requires real parser/database/API/browser workflows, native restart evidence, source/history/archive secret scans, dependency review, exact release assets and verified public bytes.
