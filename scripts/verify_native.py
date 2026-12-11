"""Native proof: owns its uvicorn children and only original synthetic local inputs."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / (sys.argv[1] if len(sys.argv) > 1 else ".artifacts/native-proof")
if not OUT.resolve().is_relative_to(ROOT / ".artifacts"):
    raise SystemExit("Proof output must stay inside this project private artifacts.")
HOME = OUT / "workspace"
OUT.mkdir(parents=True, exist_ok=True)
if HOME.exists():
    raise SystemExit("Use a fresh proof workspace; existing records were not overwritten.")
PORT = 8894
BASE = f"http://127.0.0.1:{PORT}"
process = None
client = None
sequence = 0
checks = []
exports = {}


def check(name, condition):
    assert condition, name
    checks.append(name)
    (OUT / "verification-partial.json").write_text(
        json.dumps({"status": "in_progress", "passedChecks": checks}, indent=2) + "\n"
    )


def stop(kill=False):
    global process, client
    if client:
        client.close()
        client = None
    if process and process.poll() is None:
        process.kill() if kill else process.terminate()
        process.wait(timeout=15)
    process = None


def boot(barrier=None):
    global process, client, sequence, csrf
    sequence += 1
    env = {**os.environ, "TRACEFIELD_HOME": str(HOME), "TRACEFIELD_CELL_DELAY": "0.0003"}
    env.pop("TRACEFIELD_NATIVE_BARRIER", None)
    if barrier:
        env["TRACEFIELD_NATIVE_BARRIER"] = str(barrier)
    log = (OUT / f"server-{sequence}.log").open("w")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "tracefield.app:create_app",
            "--factory",
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
        ],
        cwd=ROOT,
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    log.close()
    client = httpx.Client(base_url=BASE, timeout=15)
    for _ in range(150):
        if process.poll() is not None:
            raise RuntimeError("Owned proof child failed to start; inspect its private log.")
        try:
            if client.get("/api/health").status_code == 200:
                break
        except httpx.TransportError:
            pass
        time.sleep(0.04)
    else:
        raise RuntimeError("Owned proof server did not become ready.")
    csrf = client.get("/api/session").json()["csrf"]


def post(path, data=None, **kwargs):
    return client.post(path, json=data, headers={"X-Tracefield-CSRF": csrf}, **kwargs)


def workspace():
    return client.get("/api/workspace").json()


def begin():
    w = workspace()
    r = post(
        "/api/runs",
        {
            "source_ids": [s["id"] for s in w["sources"]],
            "expected_versions": {s["id"]: s["digest"] for s in w["sources"]},
        },
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def read(run_id):
    return client.get("/api/runs/" + run_id).json()


def wait(run_id):
    for _ in range(400):
        r = read(run_id)
        if r["state"] not in ("queued", "running"):
            return r
        time.sleep(0.02)
    raise RuntimeError("Owned native inventory did not terminate.")


def upload(content, source=None):
    data = {"name": "Customer export", "kind": "csv"}
    if source:
        data.update(source_id=source["id"], expected_digest=source["digest"])
    return client.post(
        "/api/sources",
        headers={"X-Tracefield-CSRF": csrf},
        data=data,
        files={"file": ("synthetic.csv", content)},
    )


try:
    boot()
    runtime = client.get("/api/health").json()
    w = workspace()
    check(
        "actual_owned_local_python_sqlite_service",
        runtime["ready"]
        and runtime["scope"] == "owned_local_uploaded_snapshots"
        and w["runtime"]["database"].startswith("SQLite "),
    )
    originals = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (HOME / "inputs").iterdir()
    }
    first = wait(begin())
    check(
        "actual_csv_jsonl_sqlite_inventory",
        first["state"] == "complete"
        and first["counts"]["scanned"] == 3
        and first["counts"]["rows"] == 18
        and first["counts"]["findings"] == 33,
    )
    check(
        "every_finding_masks_the_whole_value",
        all(f["masked"] == "••••••••" for r in first["results"] for f in r["findings"]),
    )
    check(
        "no_raw_cell_values_in_api_evidence",
        not any(
            x in json.dumps(first) for x in ["person1@example.test", "AAAAA1234A", "9999 1111 2222"]
        ),
    )
    f = next(f for r in first["results"] for f in r["findings"] if f["rule"] == "phone")
    review = {
        "decision": "confirmed",
        "note": "Native review of the synthetic phone field; no original value is included.",
        "expected_version": 0,
    }
    r = client.put(
        "/api/findings/" + f["id"] + "/review", headers={"X-Tracefield-CSRF": csrf}, json=review
    )
    check("actual_reasoned_review_persisted", r.status_code == 200)
    r = client.put(
        "/api/findings/" + f["id"] + "/review", headers={"X-Tracefield-CSRF": csrf}, json=review
    )
    check("stale_review_cannot_overwrite", r.status_code == 409)
    for format in ["json", "csv", "html"]:
        r = client.get("/api/runs/" + first["id"] + "/export?format=" + format)
        check(
            "actual_" + format + "_download_masks_values_and_excludes_notes",
            r.status_code == 200
            and "attachment" in r.headers["Content-Disposition"]
            and not any(
                x in r.text for x in ["person1@example.test", "AAAAA1234A", review["note"]]
            ),
        )
        exports[first["id"] + "." + format] = {
            "sha256": hashlib.sha256(r.content).hexdigest(),
            "bytes": len(r.content),
        }
    second = wait(begin())
    check(
        "unchanged_sources_reuse_exact_evidence",
        second["state"] == "complete"
        and second["counts"]["reused"] == 3
        and second["counts"]["scanned"] == 0
        and second["counts"]["readCells"] == 0,
    )
    check(
        "review_retained_for_identical_observation",
        workspace()["reviews"][f["id"]]["decision"] == "confirmed",
    )
    source = next(s for s in workspace()["sources"] if s["kind"] == "csv")
    changed = (HOME / "synthetic-seed/contacts.csv").read_bytes().replace(
        b"person1@example.test", b"changed@example.test"
    ) + b"DEMO-013,North,new@example.test,,,\r\n"
    r = upload(changed, source)
    check("actual_new_source_version", r.status_code == 200 and r.json()["version"] == 2)
    third = wait(begin())
    check(
        "only_changed_source_is_read_again",
        third["state"] == "complete"
        and third["counts"]["scanned"] == 1
        and third["counts"]["reused"] == 2
        and third["counts"]["rows"] == 19
        and third["counts"]["findings"] == 34,
    )
    changed_result = next(s for s in third["results"] if s["sourceId"] == source["id"])
    check(
        "finding_delta_is_bound_to_exact_location_and_value",
        changed_result["change"]["added"] == 2 and changed_result["change"]["removed"] == 1,
    )
    check(
        "old_complete_receipt_is_unchanged",
        read(first["id"])["evidenceHash"] == first["evidenceHash"],
    )
    count = len(workspace()["sources"])
    private_count = len(list((HOME / "inputs").iterdir()))
    r = upload(b"a,a\n1,2\n")
    check(
        "malformed_upload_leaves_no_partial_source",
        r.status_code == 422
        and len(workspace()["sources"]) == count
        and len(list((HOME / "inputs").iterdir())) == private_count,
    )
    r = upload(b"email\nstale@example.test\n", source)
    check("stale_source_version_rejected", r.status_code == 409)
    r = client.post("/api/runs", json={})
    check("missing_csrf_rejected", r.status_code == 403)
    r = client.post(
        "/api/runs",
        json={},
        headers={"X-Tracefield-CSRF": csrf, "Origin": "https://outside.invalid"},
    )
    check("foreign_origin_rejected", r.status_code == 403)
    check(
        "inventory_never_modifies_original_inputs",
        all(
            hashlib.sha256((HOME / "inputs" / n).read_bytes()).hexdigest() == digest
            for n, digest in originals.items()
        ),
    )
    stop()
    barrier = HOME / "native-before-complete.marker"
    boot(barrier)
    interrupted = begin()
    for _ in range(300):
        if barrier.exists():
            break
        time.sleep(0.02)
    else:
        raise RuntimeError("Owned child did not reach its explicit barrier.")
    check(
        "real_child_reached_pending_commit_barrier",
        barrier.read_text() == interrupted and read(interrupted)["state"] == "running",
    )
    r = client.get("/api/runs/" + interrupted + "/export")
    check("pending_inventory_cannot_export_complete_coverage", r.status_code == 409)
    w = workspace()
    r = post(
        "/api/runs",
        {
            "source_ids": [s["id"] for s in w["sources"]],
            "expected_versions": {s["id"]: s["digest"] for s in w["sources"]},
        },
    )
    check("concurrent_inventory_is_blocked_while_owned", r.status_code == 409)
    stop(kill=True)
    barrier.unlink()
    boot()
    recovered = read(interrupted)
    check(
        "actual_sigkill_restart_records_interruption",
        recovered["state"] == "interrupted" and not recovered.get("evidenceHash"),
    )
    check(
        "startup_does_not_replay_interrupted_scan",
        len(workspace()["runs"]) == 4
        and not any(r["state"] in ["queued", "running"] for r in workspace()["runs"]),
    )
    resumed = wait(begin())
    check(
        "explicit_new_run_can_reuse_valid_committed_cache",
        resumed["state"] == "complete"
        and resumed["counts"]["reused"] == 3
        and resumed["counts"]["readCells"] == 0,
    )
    import sqlite3

    c = sqlite3.connect(HOME / "control.sqlite")
    target = {
        "summary": third["results"][0]["summary"],
        "findings": third["results"][0]["findings"],
    }
    row = next(
        row for row in c.execute("SELECT key,payload FROM cache") if json.loads(row[1]) == target
    )
    c.execute("UPDATE cache SET payload=? WHERE key=?", (row[1] + " ", row[0]))
    c.commit()
    c.close()
    failed = wait(begin())
    check(
        "cache_corruption_is_a_failed_inventory",
        failed["state"] == "failed" and "integrity" in failed["reason"],
    )
    c = sqlite3.connect(HOME / "control.sqlite")
    c.execute("UPDATE cache SET payload=? WHERE key=?", (row[1], row[0]))
    c.commit()
    c.close()
    check(
        "failed_inventory_cannot_export_complete_coverage",
        client.get("/api/runs/" + failed["id"] + "/export").status_code == 409,
    )
    check(
        "complete_receipts_survive_multiple_process_restarts",
        read(first["id"])["evidenceHash"] == first["evidenceHash"]
        and read(third["id"])["evidenceHash"] == third["evidenceHash"],
    )
    # Curate only actual synthetic receipts. Original values and private notes never enter the viewer.
    w = workspace()
    w["reviews"] = {
        k: {field: value for field, value in v.items() if field != "note"}
        for k, v in w["reviews"].items()
    }
    snapshot = {
        "readOnly": True,
        "defaultRunId": third["id"],
        "workspace": w,
        "curation": {
            "scope": "Only original synthetic local native verification, with no raw input contents or private review notes.",
            "actualNativeEvidence": True,
        },
    }
    assert len(w["runs"]) == 6
    site = ROOT / "showcase"
    (site / "evidence").mkdir(exist_ok=True, parents=True)
    (site / "snapshot.json").write_text(json.dumps(snapshot, indent=2) + "\n")
    for run in w["runs"]:
        if run["state"] != "complete":
            continue
        for format in ["json", "csv", "html"]:
            r = client.get("/api/runs/" + run["id"] + "/export?format=" + format)
            assert r.status_code == 200
            (site / "evidence" / (run["id"] + "." + format)).write_bytes(r.content)
    proof = {
        "status": "passed",
        "runtime": w["runtime"],
        "usesActualSQLite": True,
        "usesMockDatabase": False,
        "nativeCheckCount": len(checks),
        "checks": checks,
        "crashCases": [
            {
                "runId": interrupted,
                "afterRestartState": recovered["state"],
                "actualSigkill": True,
                "automaticReplay": False,
            }
        ],
        "curatedRuns": len(w["runs"]),
        "defaultRunId": third["id"],
        "downloadEvidence": exports,
        "boundary": "Owned original synthetic snapshots; no filesystem crawling, external databases, cloud credentials or issued-identity verification.",
    }
    (OUT / "verification.json").write_text(json.dumps(proof, indent=2) + "\n")
    (ROOT / "docs/NATIVE_VERIFICATION.json").write_text(json.dumps(proof, indent=2) + "\n")
    (site / "verification.json").write_text(json.dumps(proof, indent=2) + "\n")
    print(
        json.dumps(
            {
                "status": "passed",
                "nativeChecks": len(checks),
                "actualCrashCases": 1,
                "curatedRuns": len(w["runs"]),
            }
        )
    )
finally:
    stop()
