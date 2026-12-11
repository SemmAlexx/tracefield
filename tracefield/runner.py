from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .readers import InvalidInput, read_cells
from .rules import finding, observations
from .store import Conflict, canonical, now, sha


class Cancelled(Exception):
    pass


class Runner:
    def __init__(self, store, cell_delay=0.0, barrier: Path | None = None):
        self.store = store
        self.delay = min(max(float(cell_delay), 0), 0.005)
        self.barrier = barrier
        if barrier and barrier.resolve().parent != store.root:
            raise ValueError("Native test barrier must stay in its owned private workspace.")
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tracefield")

    def close(self):
        self.pool.shutdown(wait=True, cancel_futures=False)

    def start(self, selected, expected):
        run = self.store.start(selected, expected)
        accepted = json.loads(canonical(run))
        self.pool.submit(self.execute, run)
        return accepted

    def check(self, run):
        if self.store.cancelled(run["id"]):
            raise Cancelled()

    def execute(self, run):
        started = time.monotonic()
        run["state"] = "running"
        run["reason"] = "Reading the selected immutable input versions."
        self.store.save_run(run)
        try:
            previous = next(
                (r for r in self.store.runs() if r["state"] == "complete" and r["id"] != run["id"]),
                None,
            )
            for source in run["sources"]:
                self.check(run)
                began = time.monotonic()
                version = self.store.version(source["versionId"])
                path = self.store.private_path(version)
                key = self.store.cache_key(version)
                payload = self.store.cached(key)
                reused = payload is not None
                if payload is None:
                    summary, cells = read_cells(path, source["kind"])
                    found = []
                    for locator, field, value in cells:
                        self.check(run)
                        if self.delay:
                            time.sleep(self.delay)
                        for rule, start, end in observations(value, field):
                            found.append(
                                finding(
                                    self.store.secret,
                                    source["id"],
                                    locator,
                                    field,
                                    value,
                                    rule,
                                    start,
                                    end,
                                )
                            )
                            if len(found) + run["counts"]["findings"] > 5000:
                                raise InvalidInput(
                                    "This inventory exceeds 5,000 findings; split the input into a smaller scope."
                                )
                    self.store.private_path(version)
                    payload = {"summary": summary, "findings": found}
                    self.store.put_cache(key, payload)
                if len(payload["findings"]) + run["counts"]["findings"] > 5000:
                    raise InvalidInput(
                        "This inventory exceeds 5,000 findings; split the selected sources."
                    )
                old = (
                    next(
                        (s for s in previous["results"] if s["sourceId"] == source["id"]),
                        None,
                    )
                    if previous
                    else None
                )
                old_ids = {f["id"] for f in old["findings"]} if old else set()
                new_ids = {f["id"] for f in payload["findings"]}
                result = {
                    "sourceId": source["id"],
                    "name": source["name"],
                    "kind": source["kind"],
                    "version": source["version"],
                    "versionId": source["versionId"],
                    "digest": source["digest"],
                    "reused": reused,
                    **payload,
                    "change": {
                        "comparedWith": previous["id"] if old else None,
                        "added": len(new_ids - old_ids),
                        "removed": len(old_ids - new_ids),
                        "retained": len(new_ids & old_ids),
                    },
                }
                run["results"].append(result)
                run["counts"]["reused" if reused else "scanned"] += 1
                run["counts"]["rows"] += payload["summary"]["rows"]
                run["counts"]["cells"] += payload["summary"]["cells"]
                run["counts"]["findings"] += len(payload["findings"])
                run["counts"]["readCells"] = run["counts"].get("readCells", 0) + (
                    0 if reused else payload["summary"]["cells"]
                )
                run["events"].append(
                    {
                        "sourceId": source["id"],
                        "label": source["name"],
                        "operation": "Reused exact input/rule evidence"
                        if reused
                        else "Read and inspected source cells",
                        "durationMs": round((time.monotonic() - began) * 1000, 3),
                        "rows": payload["summary"]["rows"],
                        "findings": len(payload["findings"]),
                        "digest": source["digest"],
                    }
                )
                self.store.save_run(run)
            self.check(run)
            if self.barrier:
                self.barrier.write_text(run["id"])
                self.barrier.chmod(0o600)
                deadline = time.monotonic() + 30
                while self.barrier.exists() and time.monotonic() < deadline:
                    self.check(run)
                    time.sleep(0.025)
                if self.barrier.exists():
                    raise InvalidInput("The explicit native test barrier timed out.")
            run["state"] = "complete"
            run["reason"] = (
                "Every selected version is covered by new observations or exact matching retained evidence. Candidate patterns still require human review."
            )
            run["evidenceHash"] = sha(
                canonical(
                    {
                        "ruleHash": run["ruleHash"],
                        "sources": run["sources"],
                        "results": run["results"],
                    }
                ).encode()
            )
        except Cancelled:
            run["state"] = "cancelled"
            run["reason"] = (
                "The operator cancelled this inventory. Partial observations do not establish complete coverage."
            )
        except (InvalidInput, Conflict) as exc:
            run["state"] = "failed"
            run["reason"] = str(exc)
        except Exception:
            run["state"] = "failed"
            run["reason"] = (
                "The inventory stopped on an unexpected local failure. No complete-coverage conclusion was recorded."
            )
        finally:
            run["finishedAt"] = now()
            run["durationMs"] = round((time.monotonic() - started) * 1000, 3)
            self.store.save_run(run)
            self.store.audit("inventory_" + run["state"], run["id"], {"counts": run["counts"]})
