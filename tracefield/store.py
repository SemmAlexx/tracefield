"""One owned local workspace, immutable inputs, masked cache and durable decisions."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .readers import MAX_BYTES, InvalidInput, read_cells
from .rules import RULE_HASH


def now():
    return datetime.now(UTC).isoformat()


def uid(prefix):
    return prefix + "_" + uuid.uuid4().hex


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(data: bytes):
    return hashlib.sha256(data).hexdigest()


class Conflict(ValueError):
    pass


class Store:
    def __init__(self, directory: Path):
        self.root = directory.resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = (self.root / "owner.lock").open("a+b")
        os.chmod(self.root / "owner.lock", 0o600)
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lock.close()
            raise Conflict(
                "This workspace already has an active owner; use that instance."
            ) from None
        self.inputs = self.root / "inputs"
        self.inputs.mkdir(exist_ok=True, mode=0o700)
        secret_file = self.root / "finding-key"
        if not secret_file.exists():
            fd = os.open(secret_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(secrets.token_bytes(32))
        self.secret = secret_file.read_bytes()
        if len(self.secret) != 32:
            raise Conflict("Private finding-key is invalid; existing state was not replaced.")
        self.db = self.root / "control.sqlite"
        with self.connect() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY,name TEXT NOT NULL,kind TEXT NOT NULL,latest TEXT);
            CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY,source_id TEXT NOT NULL,number INTEGER NOT NULL,digest TEXT NOT NULL,file TEXT NOT NULL,summary TEXT NOT NULL,created TEXT NOT NULL, UNIQUE(source_id,number));
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,state TEXT NOT NULL,declared TEXT NOT NULL,record TEXT NOT NULL,cancel INTEGER NOT NULL DEFAULT 0,created TEXT NOT NULL);
            CREATE UNIQUE INDEX IF NOT EXISTS one_active_run ON runs((1)) WHERE state IN ('queued','running');
            CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY,payload TEXT NOT NULL,digest TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY,version INTEGER NOT NULL,decision TEXT NOT NULL,note TEXT NOT NULL,updated TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS audit(sequence INTEGER PRIMARY KEY AUTOINCREMENT,created TEXT NOT NULL,action TEXT NOT NULL,subject TEXT NOT NULL,detail TEXT NOT NULL);
            """)
            for r in c.execute("SELECT * FROM runs WHERE state IN ('queued','running')").fetchall():
                record = json.loads(r["record"])
                record.update(
                    state="interrupted",
                    finishedAt=now(),
                    reason="The previous owner stopped before publishing a complete inventory. No source was changed and no scan was replayed.",
                )
                c.execute(
                    "UPDATE runs SET state=?,record=? WHERE id=?",
                    ("interrupted", canonical(record), r["id"]),
                )
        os.chmod(self.db, 0o600)

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.db, timeout=5)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=5000")
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def close(self):
        if not self.lock.closed:
            fcntl.flock(self.lock, fcntl.LOCK_UN)
            self.lock.close()

    def audit(self, action, subject, detail, connection=None):
        if connection is None:
            with self.connect() as c:
                self.audit(action, subject, detail, c)
            return
        connection.execute(
            "INSERT INTO audit(created,action,subject,detail) VALUES (?,?,?,?)",
            (now(), action, subject, canonical(detail)),
        )

    def upload(self, name, kind, data, source_id=None, expected=None):
        if kind not in ("csv", "jsonl", "sqlite"):
            raise InvalidInput("Supported types: CSV, JSONL and standalone SQLite.")
        if (
            not isinstance(name, str)
            or not 2 <= len(name.strip()) <= 80
            or any(ord(x) < 32 for x in name)
        ):
            raise InvalidInput("Give this source a printable 2–80 character name.")
        if not data or len(data) > MAX_BYTES:
            raise InvalidInput("Upload one nonempty source, at most 8 MiB.")
        version_id = uid("v")
        path = self.inputs / (version_id + "." + kind)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            summary, _ = read_cells(path, kind)
            digest = sha(data)
            with self.connect() as c:
                c.execute("BEGIN IMMEDIATE")
                if source_id:
                    source = c.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
                    if not source:
                        raise InvalidInput("Source does not exist.")
                    if source["kind"] != kind:
                        raise InvalidInput(
                            "A source keeps its original format; create another source for a different format."
                        )
                    latest = c.execute(
                        "SELECT * FROM versions WHERE id=?", (source["latest"],)
                    ).fetchone()
                    if expected != latest["digest"]:
                        raise Conflict(
                            "This source changed in another view. Reload before adding a version."
                        )
                    if latest["digest"] == digest:
                        return {
                            "id": source_id,
                            "unchanged": True,
                            "version": latest["number"],
                            "digest": digest,
                        }
                    number = latest["number"] + 1
                else:
                    if c.execute("SELECT count(*) FROM sources").fetchone()[0] >= 30:
                        raise InvalidInput("This bounded local workspace supports 30 sources.")
                    source_id = uid("s")
                    number = 1
                    c.execute(
                        "INSERT INTO sources(id,name,kind) VALUES (?,?,?)",
                        (source_id, name.strip(), kind),
                    )
                c.execute(
                    "INSERT INTO versions VALUES (?,?,?,?,?,?,?)",
                    (
                        version_id,
                        source_id,
                        number,
                        digest,
                        path.name,
                        canonical(summary),
                        now(),
                    ),
                )
                c.execute("UPDATE sources SET latest=? WHERE id=?", (version_id, source_id))
                self.audit(
                    "source_version",
                    source_id,
                    {"version": number, "digest": digest},
                    c,
                )
            os.chmod(path, 0o400)
            return {
                "id": source_id,
                "version": number,
                "digest": digest,
                "unchanged": False,
            }
        finally:
            with self.connect() as c:
                retained = c.execute("SELECT 1 FROM versions WHERE id=?", (version_id,)).fetchone()
            if not retained:
                path.unlink(missing_ok=True)

    def sources(self):
        with self.connect() as c:
            rows = c.execute(
                "SELECT s.id,s.name,s.kind,v.id versionId,v.number version,v.digest,v.summary,v.created FROM sources s JOIN versions v ON s.latest=v.id ORDER BY s.name,s.id"
            ).fetchall()
            return [{**dict(r), "summary": json.loads(r["summary"])} for r in rows]

    def version(self, version_id):
        with self.connect() as c:
            r = c.execute(
                "SELECT v.*,s.name,s.kind FROM versions v JOIN sources s ON s.id=v.source_id WHERE v.id=?",
                (version_id,),
            ).fetchone()
            if not r:
                raise InvalidInput("Source version does not exist.")
            return dict(r)

    def private_path(self, version):
        p = self.inputs / version["file"]
        if p.is_symlink() or not p.is_file() or p.resolve().parent != self.inputs:
            raise Conflict("The retained input is missing or outside the workspace.")
        if sha(p.read_bytes()) != version["digest"]:
            raise Conflict(
                "The retained input changed; no cached result may represent these bytes."
            )
        return p

    def start(self, selected, expected):
        if not selected or len(selected) != len(set(selected)) or len(selected) > 30:
            raise InvalidInput("Select 1–30 distinct sources.")
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            declared = []
            for sid in selected:
                r = c.execute(
                    "SELECT s.id,s.name,s.kind,v.id versionId,v.number version,v.digest,v.summary FROM sources s JOIN versions v ON s.latest=v.id WHERE s.id=?",
                    (sid,),
                ).fetchone()
                if not r:
                    raise InvalidInput("A selected source no longer exists.")
                if expected.get(sid) != r["digest"]:
                    raise Conflict(
                        "Source versions changed since selection. Reload and inspect them before starting."
                    )
                declared.append({**dict(r), "summary": json.loads(r["summary"])})
            if c.execute("SELECT 1 FROM runs WHERE state IN ('queued','running')").fetchone():
                raise Conflict("One inventory is already running in this workspace.")
            run = {
                "id": uid("run"),
                "state": "queued",
                "createdAt": now(),
                "finishedAt": None,
                "ruleHash": RULE_HASH,
                "sources": declared,
                "events": [],
                "results": [],
                "reason": "Waiting for the local inventory worker.",
                "counts": {
                    "scanned": 0,
                    "reused": 0,
                    "rows": 0,
                    "cells": 0,
                    "findings": 0,
                },
            }
            c.execute(
                "INSERT INTO runs(id,state,declared,record,created) VALUES (?,?,?,?,?)",
                (
                    run["id"],
                    "queued",
                    canonical(declared),
                    canonical(run),
                    run["createdAt"],
                ),
            )
            self.audit(
                "inventory_started",
                run["id"],
                {
                    "sourceVersions": [s["versionId"] for s in declared],
                    "ruleHash": RULE_HASH,
                },
                c,
            )
            return run

    def save_run(self, run):
        with self.connect() as c:
            c.execute(
                "UPDATE runs SET state=?,record=? WHERE id=?",
                (run["state"], canonical(run), run["id"]),
            )

    def run(self, run_id):
        with self.connect() as c:
            r = c.execute("SELECT record,cancel FROM runs WHERE id=?", (run_id,)).fetchone()
            if not r:
                raise InvalidInput("Inventory does not exist.")
            out = json.loads(r["record"])
            out["cancelRequested"] = bool(r["cancel"])
            return out

    def runs(self):
        with self.connect() as c:
            return [
                json.loads(r[0])
                for r in c.execute("SELECT record FROM runs ORDER BY created DESC LIMIT 100")
            ]

    def cancel(self, run_id):
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            r = c.execute("SELECT state FROM runs WHERE id=?", (run_id,)).fetchone()
            if not r or r["state"] not in ("queued", "running"):
                raise Conflict("Only an active inventory can be cancelled.")
            c.execute("UPDATE runs SET cancel=1 WHERE id=?", (run_id,))
            self.audit("cancel_requested", run_id, {}, c)

    def cancelled(self, run_id):
        with self.connect() as c:
            return bool(c.execute("SELECT cancel FROM runs WHERE id=?", (run_id,)).fetchone()[0])

    def cache_key(self, version):
        return sha(
            canonical([version["source_id"], version["digest"], RULE_HASH, "flat-cells-1"]).encode()
        )

    def cached(self, key):
        with self.connect() as c:
            r = c.execute("SELECT * FROM cache WHERE key=?", (key,)).fetchone()
        if not r:
            return None
        if sha(r["payload"].encode()) != r["digest"]:
            raise Conflict("Cached evidence failed its integrity check; inventory stopped.")
        return json.loads(r["payload"])

    def put_cache(self, key, payload):
        text = canonical(payload)
        with self.connect() as c:
            c.execute(
                "INSERT OR IGNORE INTO cache VALUES (?,?,?)",
                (key, text, sha(text.encode())),
            )

    def reviews(self):
        with self.connect() as c:
            return {r["id"]: dict(r) for r in c.execute("SELECT * FROM reviews")}

    def review(self, finding_id, decision, note, expected):
        if (
            decision not in ("confirmed", "dismissed", "unreviewed")
            or not isinstance(note, str)
            or not 8 <= len(note.strip()) <= 240
        ):
            raise InvalidInput(
                "Choose a review decision and give an 8–240 character explanation. Keep raw values out of notes."
            )
        # Findings must have actually occurred, rather than accepting an invented identifier.
        if not any(
            f["id"] == finding_id
            for r in self.runs()
            if r["state"] == "complete"
            for s in r["results"]
            for f in s["findings"]
        ):
            raise InvalidInput(
                "Only a finding from a completed retained inventory can be reviewed."
            )
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute("SELECT version FROM reviews WHERE id=?", (finding_id,)).fetchone()
            version = old[0] if old else 0
            if version != expected:
                raise Conflict("This decision changed in another view. Reload before reviewing it.")
            c.execute(
                "INSERT OR REPLACE INTO reviews VALUES (?,?,?,?,?)",
                (finding_id, version + 1, decision, note.strip(), now()),
            )
            self.audit(
                "finding_reviewed",
                finding_id,
                {"decision": decision, "version": version + 1},
                c,
            )

    def public_reviews(self, run):
        ids = {f["id"] for s in run["results"] for f in s["findings"]}
        all_reviews = self.reviews()
        return {
            key: {k: v for k, v in all_reviews[key].items() if k != "note"}
            for key in ids
            if key in all_reviews
        }
