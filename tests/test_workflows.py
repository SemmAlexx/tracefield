import csv
import io
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from tracefield.app import create_app
from tracefield.store import Conflict, Store, canonical, sha


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "workspace"), base_url="http://127.0.0.1:8892") as c:
        csrf = c.get("/api/session").json()["csrf"]
        c.headers["X-Tracefield-CSRF"] = csrf
        yield c


def wait(client, run_id):
    for _ in range(300):
        r = client.get("/api/runs/" + run_id).json()
        if r["state"] not in ("queued", "running"):
            return r
        time.sleep(0.01)
    raise AssertionError("Inventory did not reach its terminal state")


def start(client):
    w = client.get("/api/workspace").json()
    response = client.post(
        "/api/runs",
        json={
            "source_ids": [s["id"] for s in w["sources"]],
            "expected_versions": {s["id"]: s["digest"] for s in w["sources"]},
        },
    )
    assert response.status_code == 200, response.text
    return wait(client, response.json()["id"])


def upload(client, content, name="Synthetic import", kind="csv", source=None):
    data = {"name": name, "kind": kind}
    if source:
        data.update(source_id=source["id"], expected_digest=source["digest"])
    return client.post("/api/sources", data=data, files={"file": ("input." + kind, content)})


def test_full_actual_inventory_masks_values_and_fingerprints_evidence(client):
    r = start(client)
    assert (
        r["state"] == "complete"
        and r["counts"]["scanned"] == 3
        and r["counts"]["findings"] > 20
        and r["counts"]["rows"] == 18
    )
    assert r["evidenceHash"] == sha(
        canonical(
            {"ruleHash": r["ruleHash"], "sources": r["sources"], "results": r["results"]}
        ).encode()
    )
    assert not any(
        v in json.dumps(r) for v in ["person1@example.test", "AAAAA1234A", "9999 1111 2222"]
    )
    assert all(f["masked"] == "••••••••" for source in r["results"] for f in source["findings"])


def test_repeat_reuses_all_three_exact_sources(client):
    first = start(client)
    second = start(client)
    assert (
        second["state"] == "complete"
        and second["counts"]["scanned"] == 0
        and second["counts"]["reused"] == 3
        and second["counts"]["readCells"] == 0
    )
    assert first["counts"]["findings"] == second["counts"]["findings"]
    assert all(s["change"]["added"] == 0 and s["change"]["removed"] == 0 for s in second["results"])


def test_changed_snapshot_scans_only_its_new_version(client):
    first = start(client)
    source = client.get("/api/workspace").json()["sources"][0]
    response = upload(client, "email\nnew-person@example.test\n", source=source)
    assert response.status_code == 200
    second = start(client)
    assert second["counts"]["scanned"] == 1 and second["counts"]["reused"] == 2
    result = next(s for s in second["results"] if s["sourceId"] == source["id"])
    assert result["version"] == 2 and not result["reused"] and result["change"]["removed"] > 0
    assert first["sources"][0]["digest"] != result["digest"]


def test_duplicate_upload_retains_single_version_and_no_orphan(client):
    source = client.get("/api/workspace").json()["sources"][0]
    store = client.app.state.store
    v = store.version(source["versionId"])
    before = set(store.inputs.iterdir())
    r = upload(client, store.private_path(v).read_bytes(), source=source)
    assert r.status_code == 200 and r.json()["unchanged"] and set(store.inputs.iterdir()) == before


def test_source_version_compare_and_swap_blocks_stale_update(client):
    source = client.get("/api/workspace").json()["sources"][0]
    assert upload(client, "email\na@example.test\n", source=source).status_code == 200
    r = upload(client, "email\nb@example.test\n", source=source)
    assert r.status_code == 409


def test_invalid_upload_has_no_source_or_private_file_side_effect(client):
    store = client.app.state.store
    before = set(store.inputs.iterdir())
    count = len(store.sources())
    r = upload(client, "a,a\n1,2\n")
    assert (
        r.status_code == 422
        and len(store.sources()) == count
        and set(store.inputs.iterdir()) == before
    )


def test_stale_selected_input_is_refused_before_queue(client):
    w = client.get("/api/workspace").json()
    s = w["sources"][0]
    r = client.post(
        "/api/runs", json={"source_ids": [s["id"]], "expected_versions": {s["id"]: "0" * 64}}
    )
    assert r.status_code == 409 and not client.get("/api/workspace").json()["runs"]


def test_review_is_versioned_and_private_notes_stay_out_of_exports(client):
    r = start(client)
    f = r["results"][0]["findings"][0]
    body = {
        "decision": "confirmed",
        "note": "PRIVATE_REVIEW_NOTE_NOT_FOR_EXPORT",
        "expected_version": 0,
    }
    assert client.put("/api/findings/" + f["id"] + "/review", json=body).status_code == 200
    assert client.put("/api/findings/" + f["id"] + "/review", json=body).status_code == 409
    for format in ("json", "csv", "html"):
        data = client.get("/api/runs/" + r["id"] + "/export?format=" + format)
        assert (
            data.status_code == 200
            and "PRIVATE_REVIEW_NOTE_NOT_FOR_EXPORT" not in data.text
            and "person1@example.test" not in data.text
        )
        assert "attachment" in data.headers["Content-Disposition"]
    assert "confirmed" in client.get("/api/runs/" + r["id"] + "/export").text


def test_review_does_not_transfer_to_a_changed_value(client):
    assert upload(client, "email\na@example.test\n", name="Identity fixture").status_code == 200
    first = start(client)
    s = next(
        s for s in client.get("/api/workspace").json()["sources"] if s["name"] == "Identity fixture"
    )
    f = next(x for x in first["results"] if x["sourceId"] == s["id"])["findings"][0]
    assert (
        client.put(
            "/api/findings/" + f["id"] + "/review",
            json={
                "decision": "confirmed",
                "note": "Reviewed the synthetic contact field.",
                "expected_version": 0,
            },
        ).status_code
        == 200
    )
    assert upload(client, "email\nb@example.test\n", source=s).status_code == 200
    second = start(client)
    new = next(x for x in second["results"] if x["sourceId"] == s["id"])["findings"][0]
    assert f["id"] != new["id"] and new["id"] not in client.get("/api/workspace").json()["reviews"]


def test_unknown_finding_cannot_be_reviewed(client):
    r = client.put(
        "/api/findings/f_invented/review",
        json={"decision": "dismissed", "note": "Not an observed finding.", "expected_version": 0},
    )
    assert r.status_code == 422


def test_private_input_tamper_cannot_reuse_cached_evidence(client):
    first = start(client)
    store = client.app.state.store
    s = store.sources()[0]
    v = store.version(s["versionId"])
    p = store.private_path(v)
    p.chmod(0o600)
    p.write_bytes(b"email\nchanged@example.test\n")
    p.chmod(0o400)
    r = start(client)
    assert r["state"] == "failed" and "retained input changed" in r["reason"]
    assert client.get("/api/runs/" + r["id"] + "/export").status_code == 409
    assert store.run(first["id"])["evidenceHash"] == first["evidenceHash"]


def test_cache_integrity_failure_is_not_a_clean_inventory(client):
    start(client)
    store = client.app.state.store
    with store.connect() as c:
        c.execute("UPDATE cache SET payload='{}'")
    r = start(client)
    assert r["state"] == "failed" and "integrity" in r["reason"]


def test_csv_formula_neutralization_and_html_escaping(client):
    assert upload(client, "email\nsafe@example.test\n", name="=1+2").status_code == 200
    assert (
        upload(
            client, "email\nsafe@example.test\n", name="<img src=x onerror=alert(1)>"
        ).status_code
        == 200
    )
    r = start(client)
    export = client.get("/api/runs/" + r["id"] + "/export?format=csv")
    rows = list(csv.reader(io.StringIO(export.text.lstrip("\ufeff"))))
    assert any(row[0] == "'=1+2" for row in rows)
    text = client.get("/api/runs/" + r["id"] + "/export?format=html").text
    assert "<img src=x" not in text and "&lt;img src=x" in text


def test_csrf_origin_host_and_body_boundaries(client):
    w = client.get("/api/workspace").json()
    payload = {
        "source_ids": [w["sources"][0]["id"]],
        "expected_versions": {w["sources"][0]["id"]: w["sources"][0]["digest"]},
    }
    assert (
        client.post("/api/runs", json=payload, headers={"X-Tracefield-CSRF": "wrong"}).status_code
        == 403
    )
    assert (
        client.post(
            "/api/runs", json=payload, headers={"Origin": "https://foreign.test"}
        ).status_code
        == 403
    )
    assert client.get("/api/health", headers={"Host": "foreign.test"}).status_code == 403
    assert client.post("/api/runs", content=b"x" * (9 * 1024 * 1024)).status_code == 413


def test_control_store_and_inputs_do_not_record_raw_findings(client):
    start(client)
    s = client.app.state.store
    with s.connect() as c:
        records = "".join(
            str(tuple(r))
            for table in ("runs", "cache", "audit")
            for r in c.execute("SELECT * FROM " + table)
        )
    assert "person1@example.test" not in records and "AAAAA1234A" not in records
    assert s.db.stat().st_mode & 0o777 == 0o600
    assert all(p.stat().st_mode & 0o777 == 0o400 for p in s.inputs.iterdir())


def test_twenty_contenders_admit_one_exact_inventory(tmp_path):
    store = Store(tmp_path / "workspace")
    store.upload("Synthetic", "csv", b"email\na@example.test\n")
    s = store.sources()[0]
    barrier = threading.Barrier(20)

    def attempt(_):
        barrier.wait()
        try:
            store.start([s["id"]], {s["id"]: s["digest"]})
            return "admitted"
        except Conflict:
            return "blocked"

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(attempt, range(20)))
    assert results.count("admitted") == 1 and results.count("blocked") == 19
    store.close()


def test_workspace_owner_lock_and_restart_retain_interruption(tmp_path):
    path = tmp_path / "workspace"
    s = Store(path)
    s.upload("Synthetic", "csv", b"email\na@example.test\n")
    source = s.sources()[0]
    r = s.start([source["id"]], {source["id"]: source["digest"]})
    with pytest.raises(Conflict, match="active owner"):
        Store(path)
    s.close()
    s = Store(path)
    assert s.run(r["id"])["state"] == "interrupted" and len(s.runs()) == 1
    s.close()


def test_actual_cancellation_never_exports_partial_coverage(tmp_path):
    with TestClient(
        create_app(tmp_path / "workspace", cell_delay=0.002, seed=False),
        base_url="http://127.0.0.1:8892",
    ) as c:
        c.headers["X-Tracefield-CSRF"] = c.get("/api/session").json()["csrf"]
        assert upload(c, "email\n" + "cancel@example.test\n" * 1000).status_code == 200
        s = c.get("/api/workspace").json()["sources"][0]
        r = c.post(
            "/api/runs", json={"source_ids": [s["id"]], "expected_versions": {s["id"]: s["digest"]}}
        ).json()
        assert c.post("/api/runs/" + r["id"] + "/cancel").status_code == 200
        outcome = wait(c, r["id"])
        assert (
            outcome["state"] == "cancelled"
            and c.get("/api/runs/" + r["id"] + "/export").status_code == 409
        )
