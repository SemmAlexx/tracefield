from __future__ import annotations

import csv
import html
import io
import os
import platform
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware

from .readers import MAX_BYTES, InvalidInput
from .rules import CONTRACT, RULE_HASH
from .runner import Runner
from .store import Conflict, Store, canonical, now

ROOT = Path(__file__).resolve().parent.parent


class ScanRequest(BaseModel):
    source_ids: list[str] = Field(min_length=1, max_length=30)
    expected_versions: dict[str, str]


class ReviewRequest(BaseModel):
    decision: str
    note: str = Field(min_length=8, max_length=240)
    expected_version: int = Field(ge=0)


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH"):
            return await self.app(scope, receive, send)
        body = bytearray()
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            body.extend(event.get("body", b""))
            if len(body) > MAX_BYTES + 128 * 1024:
                return await JSONResponse(
                    {"error": "Upload exceeds the bounded request limit."}, 413
                )(scope, receive, send)
            if not event.get("more_body"):
                break
        first = True

        async def replay():
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


class LocalBoundary(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self.sessions = {}

    async def dispatch(self, request, call_next):
        host = request.url.hostname
        if host not in ("127.0.0.1", "localhost", "::1"):
            return JSONResponse({"error": "Use the loopback workspace address."}, 403)
        if request.client and request.client.host not in (
            "127.0.0.1",
            "::1",
            "testclient",
        ):
            return JSONResponse({"error": "This workspace accepts local connections only."}, 403)
        if request.url.path.startswith("/api/") and request.method not in (
            "GET",
            "HEAD",
            "OPTIONS",
        ):
            origin = request.headers.get("origin")
            if origin and (
                urlparse(origin).scheme != "http"
                or urlparse(origin).netloc != request.headers.get("host")
            ):
                return JSONResponse(
                    {"error": "This operation must originate from the local workspace."},
                    403,
                )
            token = request.cookies.get("tracefield_session", "")
            session = self.sessions.get(token)
            if (
                not session
                or time.monotonic() - session[1] > 8 * 3600
                or not secrets.compare_digest(
                    request.headers.get("x-tracefield-csrf", ""), session[0]
                )
            ):
                return JSONResponse(
                    {
                        "error": "Open the local workspace to obtain a valid session before making changes."
                    },
                    403,
                )
        response = await call_next(request)
        if request.url.path == "/api/session":
            token = request.cookies.get("tracefield_session", "")
            session = self.sessions.get(token)
            if not session or time.monotonic() - session[1] > 8 * 3600:
                token = secrets.token_urlsafe(32)
                session = (secrets.token_urlsafe(32), time.monotonic())
                self.sessions[token] = session
                if len(self.sessions) > 2048:
                    self.sessions.pop(next(iter(self.sessions)))
            response = JSONResponse({"csrf": session[0]})
            response.set_cookie(
                "tracefield_session",
                token,
                httponly=True,
                samesite="strict",
                max_age=8 * 3600,
                path="/",
            )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response


def create_app(directory: Path | None = None, cell_delay: float | None = None, seed=True):
    directory = directory or Path(os.environ.get("TRACEFIELD_HOME", ROOT / ".tracefield"))

    @asynccontextmanager
    async def lifespan(app):
        store = Store(Path(directory))
        barrier = os.environ.get("TRACEFIELD_NATIVE_BARRIER")
        runner = Runner(
            store,
            cell_delay
            if cell_delay is not None
            else float(os.environ.get("TRACEFIELD_CELL_DELAY", "0")),
            Path(barrier) if barrier else None,
        )
        app.state.store = store
        app.state.runner = runner
        if seed and not store.sources():
            from scripts.make_samples import create

            folder = create(store.root / "synthetic-seed")
            for name, file, kind in [
                ("Customer export", "contacts.csv", "csv"),
                ("Supplier contacts", "vendors.jsonl", "jsonl"),
                ("Service directory", "service.sqlite", "sqlite"),
            ]:
                store.upload(name, kind, (folder / file).read_bytes())
        try:
            yield
        finally:
            runner.close()
            store.close()

    app = FastAPI(
        title="Tracefield",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(LocalBoundary)
    app.add_middleware(BodyLimit)

    @app.exception_handler(InvalidInput)
    async def invalid(_, exc):
        return JSONResponse({"error": str(exc)}, 422)

    @app.exception_handler(Conflict)
    async def conflict(_, exc):
        return JSONResponse({"error": str(exc)}, 409)

    @app.get("/api/session")
    def session():
        return {}

    @app.get("/api/health")
    def health():
        return {
            "name": "Tracefield",
            "version": "1.0.0",
            "ready": True,
            "scope": "owned_local_uploaded_snapshots",
            "ruleHash": RULE_HASH,
        }

    @app.get("/api/workspace")
    def workspace():
        return {
            "sources": app.state.store.sources(),
            "runs": app.state.store.runs(),
            "reviews": app.state.store.reviews(),
            "contract": {**CONTRACT, "hash": RULE_HASH},
            "runtime": {
                "python": platform.python_version(),
                "database": "SQLite " + sqlite3.sqlite_version,
                "scope": "owned_local_uploaded_snapshots",
            },
        }

    @app.post("/api/sources")
    async def upload(
        name: str = Form(...),
        kind: str = Form(...),
        source_id: str = Form(""),
        expected_digest: str = Form(""),
        file: UploadFile = File(...),
    ):
        data = await file.read(MAX_BYTES + 1)
        return app.state.store.upload(name, kind, data, source_id or None, expected_digest or None)

    @app.post("/api/runs")
    def start(body: ScanRequest):
        return app.state.runner.start(body.source_ids, body.expected_versions)

    @app.get("/api/runs/{run_id}")
    def run(run_id: str):
        return app.state.store.run(run_id)

    @app.post("/api/runs/{run_id}/cancel")
    def cancel(run_id: str):
        app.state.store.cancel(run_id)
        return {"requested": True}

    @app.put("/api/findings/{finding_id}/review")
    def review(finding_id: str, body: ReviewRequest):
        app.state.store.review(finding_id, body.decision, body.note, body.expected_version)
        return {"saved": True}

    @app.get("/api/runs/{run_id}/export")
    def export(run_id: str, format: str = "json"):
        store = app.state.store
        r = store.run(run_id)
        if r["state"] != "complete":
            raise Conflict("Only a complete inventory can produce a complete-coverage export.")
        reviews = store.public_reviews(r)
        payload = {
            "schema": "tracefield-evidence-1",
            "exportedAt": now(),
            "run": r,
            "reviewSnapshot": reviews,
            "privacy": "Cell values are fully masked. Source names and field labels are operator-supplied metadata. Private notes and original input files are excluded.",
            "limitations": CONTRACT,
        }
        headers = {"Content-Disposition": f'attachment; filename="tracefield-{run_id}.{format}"'}
        if format == "json":
            return Response(canonical(payload), media_type="application/json", headers=headers)
        records = []
        for result in r["results"]:
            for f in result["findings"]:
                records.append(
                    [
                        result["name"],
                        result["version"],
                        f["locator"],
                        f["field"],
                        f["rule"],
                        f["masked"],
                        reviews.get(f["id"], {}).get("decision", "unreviewed"),
                    ]
                )
        if format == "csv":
            text = io.StringIO(newline="")
            w = csv.writer(text)
            w.writerow(
                [
                    "source",
                    "version",
                    "location",
                    "field",
                    "candidate_rule",
                    "masked_value",
                    "review",
                ]
            )
            for row in records:
                w.writerow(
                    [
                        (
                            "'" + v
                            if isinstance(v, str)
                            and v.lstrip().startswith(("=", "+", "-", "@", "\t", "\r"))
                            else v
                        )
                        for v in row
                    ]
                )
            return Response("\ufeff" + text.getvalue(), media_type="text/csv", headers=headers)
        if format == "html":
            rows = "".join(
                "<tr>" + "".join("<td>" + html.escape(str(v)) + "</td>" for v in row) + "</tr>"
                for row in records
            )
            body = (
                '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Tracefield inventory</title><style>body{font:16px system-ui;margin:4vw;color:#18223b;background:#faf9f4}h1{font-size:36px}code,td{overflow-wrap:anywhere}table{border-collapse:collapse;width:100%}td,th{border:1px solid #cad0db;padding:10px;text-align:left}small{display:block;margin:20px 0}section{overflow:auto}</style><h1>Tracefield · Masked inventory</h1><p>'
                + html.escape(r["reason"])
                + "</p><code>"
                + html.escape(r["id"])
                + " · "
                + html.escape(r["evidenceHash"])
                + "</code><small>Pattern candidates require review. Zero findings do not certify safety, identity validity or compliance. Raw cell values and private review notes are excluded.</small><section><table><thead><tr>"
                + "".join(
                    "<th>" + v + "</th>"
                    for v in [
                        "Source",
                        "Version",
                        "Location",
                        "Field",
                        "Candidate rule",
                        "Masked value",
                        "Review",
                    ]
                )
                + "</tr></thead><tbody>"
                + rows
                + "</tbody></table></section></html>"
            )
            return HTMLResponse(body, headers=headers)
        raise InvalidInput("Choose json, csv or html.")

    dist = ROOT / "frontend/dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app
