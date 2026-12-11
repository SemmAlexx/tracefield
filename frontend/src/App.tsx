import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, archive, recorded, exportHref, session } from "./api";
import type { Workspace, Run, Source, Finding, Result } from "./types";
const short = (s?: string) => (s ? s.slice(0, 10) + "…" + s.slice(-6) : "—");
const when = (s: string) =>
  new Date(s).toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: "UTC",
  });
const names: Record<string, string> = {
  email: "Email",
  pan: "PAN shape",
  aadhaar: "12-digit ID",
  phone: "Phone",
};
function Glyph({ kind = "mark" }: { kind?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true">
      {kind === "mark" ? (
        <>
          <path d="M5 9h22M5 16h14M5 23h22" />
          <circle cx="24" cy="16" r="3" />
        </>
      ) : (
        <>
          <path d="M7 4h12l6 6v18H7zM19 4v7h6M11 16h10M11 21h7" />
        </>
      )}
    </svg>
  );
}
function Dialog({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
    return () => ref.current?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <div className="dialog-top">
        <span className="eyebrow">LOCAL WORKSPACE</span>
        <button className="icon" onClick={close} aria-label="Close dialog">
          ×
        </button>
      </div>
      <h2>{title}</h2>
      {children}
    </dialog>
  );
}
export default function App() {
  const [w, setW] = useState<Workspace | null>(null),
    [runId, setRunId] = useState(""),
    [view, setView] = useState("inventory"),
    [selected, setSelected] = useState<string[]>([]),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [offline, setOffline] = useState(false),
    [busy, setBusy] = useState(false),
    [upload, setUpload] = useState(false),
    [versionSource, setVersionSource] = useState<Source | null>(null),
    [sourceName, setSourceName] = useState(""),
    [kind, setKind] = useState("csv"),
    [file, setFile] = useState<File | null>(null),
    [review, setReview] = useState<{ f: Finding; r: Result } | null>(null),
    [note, setNote] = useState(""),
    [decision, setDecision] = useState("confirmed"),
    [reviewVersion, setReviewVersion] = useState(0),
    [query, setQuery] = useState(""),
    [ruleFilter, setRuleFilter] = useState("all"),
    [statusFilter, setStatusFilter] = useState("all");
  const run = w?.runs.find((r) => r.id === runId) ?? null;
  const active = w?.runs.find((r) => ["queued", "running"].includes(r.state));
  async function load() {
    try {
      const data: Workspace = await api("/api/workspace");
      setW(data);
      setOffline(false);
      return data;
    } catch (e) {
      setError((e as Error).message);
      setOffline(true);
      return null;
    }
  }
  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setInterval> | undefined;
    (async () => {
      try {
        await session();
        const data = (await api("/api/workspace")) as Workspace;
        if (!alive) return;
        setW(data);
        setSelected(data.sources.map((s) => s.id));
        if (recorded) {
          const a = await archive();
          setRunId(a.defaultRunId);
        } else if (data.runs[0]) setRunId(data.runs[0].id);
        if (!recorded)
          timer = setInterval(() => {
            if (alive) void load();
          }, 1000);
      } catch (e) {
        if (alive) {
          setError((e as Error).message);
          setOffline(true);
        }
      }
    })();
    return () => {
      alive = false;
      if (timer) clearInterval(timer);
    };
  }, []);
  async function start() {
    if (!w) return;
    setBusy(true);
    setError("");
    try {
      const r: Run = await api("/api/runs", "POST", {
        source_ids: selected,
        expected_versions: Object.fromEntries(
          w.sources
            .filter((s) => selected.includes(s.id))
            .map((s) => [s.id, s.digest]),
        ),
      });
      await load();
      setRunId(r.id);
      setView("inventory");
      setNotice(
        "The inventory is bound to the selected input versions and detector contract.",
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function openUpload(s: Source | null = null) {
    setVersionSource(s);
    setSourceName(s?.name ?? "");
    setKind(s?.kind ?? "csv");
    setFile(null);
    setUpload(true);
    setError("");
  }
  async function submitUpload() {
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      const data = new FormData();
      data.append("name", sourceName);
      data.append("kind", kind);
      data.append("file", file);
      if (versionSource) {
        data.append("source_id", versionSource.id);
        data.append("expected_digest", versionSource.digest);
      }
      const result = await api("/api/sources", "POST", data);
      await load();
      if (!versionSource) setSelected((x) => [...x, result.id]);
      setUpload(false);
      setNotice(
        result.unchanged
          ? "These bytes already represent the latest source version. No duplicate version was created."
          : "Input validated and retained privately. Start a new inventory to inspect this version.",
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function openReview(f: Finding, r: Result) {
    const old = w?.reviews[f.id];
    setReview({ f, r });
    setReviewVersion(old?.version ?? 0);
    setDecision(
      old?.decision === "unreviewed"
        ? "confirmed"
        : (old?.decision ?? "confirmed"),
    );
    setNote(old?.note ?? "");
    setError("");
  }
  async function saveReview() {
    if (!review) return;
    setBusy(true);
    setError("");
    try {
      await api(`/api/findings/${review.f.id}/review`, "PUT", {
        decision,
        note,
        expected_version: reviewVersion,
      });
      await load();
      setReview(null);
      setNotice(
        "Decision saved for this exact observed value, location and detector contract.",
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function cancel() {
    if (!run) return;
    setError("");
    try {
      await api(`/api/runs/${run.id}/cancel`, "POST", {});
      await load();
      setNotice(
        "Cancellation requested. Inspect the terminal result before drawing a coverage conclusion.",
      );
    } catch (e) {
      setError((e as Error).message);
    }
  }
  const findings =
    run?.results.flatMap((r) => r.findings.map((f) => ({ f, r }))) ?? [];
  const filtered = findings.filter(
    ({ f, r }) =>
      (ruleFilter === "all" || f.rule === ruleFilter) &&
      (statusFilter === "all" ||
        (w?.reviews[f.id]?.decision ?? "unreviewed") === statusFilter) &&
      `${r.name} ${f.field} ${f.locator} ${names[f.rule]}`
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  const totals = Object.fromEntries(
    Object.keys(names).map((k) => [
      k,
      findings.filter((x) => x.f.rule === k).length,
    ]),
  );
  const completed = run?.state === "complete";
  return (
    <div className="shell">
      <header className="site-header">
        <a
          href={recorded ? "https://semmalexx.github.io/" : "/"}
          className="brand"
        >
          <span className="brand-mark">
            <Glyph />
          </span>
          <span>
            tracefield<small>KNOW WHAT YOUR DATA CARRIES</small>
          </span>
        </a>
        <nav aria-label="Workspace views">
          {[
            ["inventory", "Inventory"],
            ["findings", "Findings"],
            ["history", "History"],
          ].map(([key, label]) => (
            <button
              key={key}
              className={view === key ? "active" : ""}
              onClick={() => setView(key)}
            >
              {label}
              <span>
                {key === "findings"
                  ? findings.length
                  : key === "history"
                    ? (w?.runs.length ?? 0)
                    : "↗"}
              </span>
            </button>
          ))}
        </nav>
        <div className="local-state">
          <i />
          {recorded ? "Recorded evidence" : "Local workspace"}
        </div>
      </header>
      {recorded && (
        <div className="recorded-strip">
          <span>
            Actual synthetic inventories · Read-only viewer · No files are
            processed on this website
          </span>
          <a href="https://github.com/SemmAlexx/tracefield/blob/main/docs/LOCAL_SETUP.md">
            Run the complete workbench ↗
          </a>
        </div>
      )}
      <main>
        <section className="intro">
          <div>
            <p className="eyebrow">DATA AUTOMATION / 01</p>
            <h1>
              {view === "inventory" ? (
                <>
                  Know what is inside.
                  <br />
                  <em>Before it goes outside.</em>
                </>
              ) : view === "findings" ? (
                <>
                  A pattern is a clue.
                  <br />
                  <em>You make the decision.</em>
                </>
              ) : (
                <>
                  Keep the trail.
                  <br />
                  <em>Repeat the right work.</em>
                </>
              )}
            </h1>
          </div>
          <p>
            {view === "inventory"
              ? "Inspect the snapshots you choose. Keep the values masked. Reuse evidence only when the bytes and rules still agree."
              : view === "findings"
                ? "Review candidate patterns with their exact source and location. A match does not verify an identity."
                : "Each run keeps its source versions, detector fingerprint and actual coverage. Failed or interrupted work is never presented as complete."}
          </p>
        </section>
        {error && !upload && !review && (
          <div role="alert" className="message error">
            {error}
            <button aria-label="Dismiss error" onClick={() => setError("")}>
              ×
            </button>
          </div>
        )}
        {notice && (
          <div role="status" className="message notice">
            {notice}
            <button aria-label="Dismiss notice" onClick={() => setNotice("")}>
              ×
            </button>
          </div>
        )}
        {offline && (
          <div className="message error">
            The local service is unavailable. Existing observations remain
            visible; refresh the connection before changing anything.
          </div>
        )}
        {!w ? (
          <div className="empty">Opening the local data inventory…</div>
        ) : (
          <>
            <div className="workspace-bar">
              <div>
                <span className="eyebrow">SELECTED SCOPE</span>
                <strong>
                  {selected.length} of {w.sources.length} sources
                </strong>
                <small>CSV · JSONL · SQLite snapshots</small>
              </div>
              <div className="bar-actions">
                <button
                  className="button secondary"
                  disabled={recorded || busy || !!active}
                  onClick={() => openUpload()}
                >
                  ＋ Add snapshot
                </button>
                <button
                  className="button primary"
                  disabled={recorded || busy || !!active || !selected.length}
                  onClick={() => void start()}
                >
                  Run inventory <span>↗</span>
                </button>
              </div>
            </div>
            {view === "inventory" && (
              <div className="inventory-layout">
                <aside className="source-rail">
                  <div className="rail-heading">
                    <h2>Sources</h2>
                    <span>{w.sources.length.toString().padStart(2, "0")}</span>
                  </div>
                  <p className="rail-copy">
                    Only the snapshots you explicitly upload. Original values
                    stay in your private workspace.
                  </p>
                  {w.sources.map((s) => (
                    <article
                      className={
                        "source-card " +
                        (selected.includes(s.id) ? "selected" : "")
                      }
                      key={s.id}
                    >
                      <div className="source-card-top">
                        <input
                          aria-label={"Include " + s.name}
                          type="checkbox"
                          checked={selected.includes(s.id)}
                          disabled={recorded || !!active}
                          onChange={(e) =>
                            setSelected((x) =>
                              e.target.checked
                                ? [...x, s.id]
                                : x.filter((id) => id !== s.id),
                            )
                          }
                        />
                        <span className="file-type">
                          {s.kind.toUpperCase()}
                        </span>
                        <span>v{s.version}</span>
                      </div>
                      <h3>{s.name}</h3>
                      <p>
                        {s.summary.rows} rows <span>·</span>{" "}
                        {s.summary.fields.length} fields
                      </p>
                      <code title={s.digest}>{short(s.digest)}</code>
                      <button
                        className="text-button"
                        disabled={recorded || busy || !!active}
                        onClick={() => openUpload(s)}
                      >
                        Add version ↗
                      </button>
                    </article>
                  ))}
                  <div className="rail-note">
                    <span>↳</span>
                    <p>
                      Same source, same bytes, same detector contract: retained
                      observations can be reused.
                    </p>
                  </div>
                </aside>
                <section className="inventory-main">
                  {!run ? (
                    <div className="first-run">
                      <span className="large-glyph">
                        <Glyph />
                      </span>
                      <p className="eyebrow">READY TO LOOK CLOSER</p>
                      <h2>
                        Make the unknown
                        <br />
                        inspectable.
                      </h2>
                      <p>
                        Three original synthetic snapshots are ready. Start an
                        inventory to see real masked findings and exact
                        coverage.
                      </p>
                      <button
                        className="button primary"
                        disabled={recorded || busy}
                        onClick={() => void start()}
                      >
                        Inspect selected sources ↗
                      </button>
                      <small>
                        Candidate patterns. Human decisions. No identity
                        verification.
                      </small>
                    </div>
                  ) : (
                    <>
                      <div className={"run-banner " + run.state}>
                        <span className={"state " + run.state}>
                          {run.state}
                        </span>
                        <code>{short(run.id)}</code>
                        <span>{when(run.createdAt)} UTC</span>
                        {["queued", "running"].includes(run.state) && (
                          <button
                            className="text-button"
                            onClick={() => void cancel()}
                            disabled={busy || run.cancelRequested}
                          >
                            Cancel inventory
                          </button>
                        )}
                      </div>
                      <div className="run-overview">
                        <p className="eyebrow">
                          {completed
                            ? "RECORDED COVERAGE"
                            : "INVENTORY OUTCOME"}
                        </p>
                        <h2>
                          {completed
                            ? "A clearer view of your data."
                            : run.state === "running" || run.state === "queued"
                              ? "Inspecting the selected snapshots."
                              : "Coverage needs another look."}
                        </h2>
                        <p className="run-reason">{run.reason}</p>
                        <div className="coverage">
                          <div>
                            <strong>
                              {run.results.length}
                              <small>/{run.sources.length}</small>
                            </strong>
                            <span>sources covered</span>
                          </div>
                          <div>
                            <strong>{run.counts.rows}</strong>
                            <span>rows inventoried</span>
                          </div>
                          <div>
                            <strong>{run.counts.scanned}</strong>
                            <span>freshly inspected</span>
                          </div>
                          <div>
                            <strong>{run.counts.reused}</strong>
                            <span>exact evidence reused</span>
                          </div>
                        </div>
                      </div>
                      <div className="pattern-section">
                        <div className="section-heading">
                          <h3>Candidate pattern map</h3>
                          <span>{run.counts.findings} observations</span>
                        </div>
                        <div className="pattern-summary">
                          {Object.entries(names).map(([key, label]) => (
                            <button
                              key={key}
                              onClick={() => {
                                setRuleFilter(key);
                                setView("findings");
                              }}
                            >
                              <span>{label}</span>
                              <strong>{totals[key] ?? 0}</strong>
                              <small>Inspect →</small>
                            </button>
                          ))}
                        </div>
                        <div className="matrix-wrap">
                          <table className="pattern-matrix">
                            <thead>
                              <tr>
                                <th>Source / version</th>
                                {Object.entries(names).map(([key, n]) => (
                                  <th key={key}>{n}</th>
                                ))}
                                <th>Evidence</th>
                              </tr>
                            </thead>
                            <tbody>
                              {run.results.map((r) => (
                                <tr key={r.sourceId}>
                                  <th>
                                    <span>{r.name}</span>
                                    <small>
                                      v{r.version} · {r.summary.rows} rows
                                    </small>
                                  </th>
                                  {Object.keys(names).map((k) => {
                                    const n = r.findings.filter(
                                      (f) => f.rule === k,
                                    ).length;
                                    return (
                                      <td key={k}>
                                        <span
                                          className={
                                            "heat " + (n ? "found" : "none")
                                          }
                                        >
                                          {n || "—"}
                                        </span>
                                      </td>
                                    );
                                  })}
                                  <td>
                                    <span
                                      className={
                                        "reuse " + (r.reused ? "yes" : "")
                                      }
                                    >
                                      {r.reused ? "Reused" : "New scan"}
                                    </span>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                      <div className="observation-journal">
                        <div className="section-heading">
                          <h3>The work actually performed</h3>
                          <span>{run.events.length} sources</span>
                        </div>
                        {run.events.map((e, i) => (
                          <details key={e.sourceId}>
                            <summary>
                              <span className="event-number">
                                {String(i + 1).padStart(2, "0")}
                              </span>
                              <span>
                                <b>{e.label}</b>
                                <small>{e.operation}</small>
                              </span>
                              <span>
                                {e.findings} matches
                                <small>{e.durationMs.toFixed(1)} ms</small>
                              </span>
                            </summary>
                            <div className="event-detail">
                              <span>{e.rows} rows covered</span>
                              <code>{e.digest}</code>
                            </div>
                          </details>
                        ))}
                        {!run.events.length && (
                          <p className="subtle">
                            The worker has not published a source observation
                            yet.
                          </p>
                        )}
                      </div>
                      {completed && (
                        <div className="evidence-pack">
                          <div>
                            <p className="eyebrow">PORTABLE, MASKED EVIDENCE</p>
                            <h3>
                              Take the findings.
                              <br />
                              Keep the values private.
                            </h3>
                            <p>
                              Original inputs and private review notes are
                              excluded.
                            </p>
                            <code>{run.evidenceHash}</code>
                          </div>
                          <div className="export-links">
                            {["json", "csv", "html"].map((format) => (
                              <a
                                key={format}
                                href={exportHref(run.id, format)}
                                download
                              >
                                {format.toUpperCase()} evidence <span>↓</span>
                              </a>
                            ))}
                          </div>
                        </div>
                      )}
                    </>
                  )}
                </section>
              </div>
            )}
            {view === "findings" && (
              <section className="findings-section">
                <div className="findings-heading">
                  <div>
                    <p className="eyebrow">MASKED OBSERVATIONS</p>
                    <h2>Review the context.</h2>
                    <p>
                      {run
                        ? short(run.id) + " · " + run.state
                        : "Start an inventory to create candidate findings."}
                    </p>
                  </div>
                  <span className="count-big">
                    {findings.length}
                    <small>candidate matches</small>
                  </span>
                </div>
                <div className="filters">
                  <label>
                    Search source or field
                    <input
                      type="search"
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      placeholder="Source, field or location…"
                    />
                  </label>
                  <label>
                    Candidate pattern
                    <select
                      aria-label="Candidate pattern"
                      value={ruleFilter}
                      onChange={(e) => setRuleFilter(e.target.value)}
                    >
                      <option value="all">All patterns</option>
                      {Object.entries(names).map(([id, name]) => (
                        <option key={id} value={id}>
                          {name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Review state
                    <select
                      aria-label="Review state"
                      value={statusFilter}
                      onChange={(e) => setStatusFilter(e.target.value)}
                    >
                      <option value="all">All decisions</option>
                      <option value="unreviewed">Unreviewed</option>
                      <option value="confirmed">Confirmed</option>
                      <option value="dismissed">Dismissed</option>
                    </select>
                  </label>
                </div>
                <div className="findings-table-wrap">
                  <table className="findings-table">
                    <thead>
                      <tr>
                        <th>Source / location</th>
                        <th>Field</th>
                        <th>Candidate</th>
                        <th>Matched value</th>
                        <th>Decision</th>
                        <th>Review</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filtered.map(({ f, r }) => (
                        <tr key={f.id}>
                          <td>
                            <b>{r.name}</b>
                            <small>{f.locator}</small>
                          </td>
                          <td>
                            <code>{f.field}</code>
                          </td>
                          <td>{names[f.rule]}</td>
                          <td>
                            <span className="masked">{f.masked}</span>
                            <small>{f.matchLength} characters</small>
                          </td>
                          <td>
                            <span
                              className={
                                "decision " +
                                (w.reviews[f.id]?.decision ?? "unreviewed")
                              }
                            >
                              {w.reviews[f.id]?.decision ?? "unreviewed"}
                            </span>
                          </td>
                          <td>
                            <button
                              className="text-button"
                              disabled={recorded || !completed}
                              data-finding-id={f.id}
                              aria-label={
                                "Review " +
                                names[f.rule] +
                                " in " +
                                r.name +
                                " at " +
                                f.locator
                              }
                              onClick={() => openReview(f, r)}
                            >
                              Inspect ↗
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {!filtered.length && (
                  <div className="empty">
                    {findings.length
                      ? "No observations match these filters."
                      : "No candidate observations recorded in this run. This does not certify the data as safe."}
                  </div>
                )}
                <div className="table-foot">
                  {filtered.length} shown · raw cell values are fully masked
                </div>
              </section>
            )}
            {view === "history" && (
              <section className="history-section">
                <div className="section-heading">
                  <h2>The inventory record</h2>
                  <span>Newest 100 runs</span>
                </div>
                <div className="history-list">
                  {w.runs.map((r) => (
                    <article key={r.id}>
                      <div>
                        <span className={"state " + r.state}>{r.state}</span>
                        <code>{short(r.id)}</code>
                        <small>{when(r.createdAt)} UTC</small>
                      </div>
                      <div>
                        <strong>{r.counts.findings} candidates</strong>
                        <small>
                          {r.counts.scanned} inspected · {r.counts.reused}{" "}
                          reused · {r.results.length}/{r.sources.length} sources
                        </small>
                      </div>
                      <button
                        className="button secondary"
                        onClick={() => {
                          setRunId(r.id);
                          setView("inventory");
                        }}
                        aria-label={"Open inventory " + r.id}
                      >
                        Open record ↗
                      </button>
                    </article>
                  ))}
                  {!w.runs.length && (
                    <div className="empty">
                      The first inventory has not been started.
                    </div>
                  )}
                </div>
              </section>
            )}
            <section className="contract-note">
              <span className="asterisk">✳</span>
              <div>
                <strong>Patterns are evidence to review.</strong>
                <p>
                  These detectors do not verify identities or guarantee complete
                  personal-data discovery. Zero findings do not certify safety
                  or compliance. Source names and field labels are metadata you
                  supply.
                </p>
              </div>
              <a href="https://github.com/SemmAlexx/tracefield/blob/main/docs/DETECTORS.md">
                Read the detector contract ↗
              </a>
            </section>
          </>
        )}
      </main>
      <footer>
        <span>TRACEFIELD / 1.0</span>
        <p>
          {recorded
            ? "Actual recorded synthetic observations · Read-only viewer"
            : "One local operator · Explicit uploads · Private source values"}
        </p>
        <a href="https://github.com/SemmAlexx/tracefield">
          Source & verification ↗
        </a>
      </footer>
      {upload && (
        <Dialog
          title={versionSource ? "Add a source version" : "Add a data snapshot"}
          close={() => setUpload(false)}
        >
          {error && (
            <p role="alert" className="dialog-error">
              {error}
            </p>
          )}
          <p className="dialog-copy">
            Upload one flat UTF-8 CSV/JSONL file or a standalone SQLite snapshot
            with ordinary primary-key tables. Maximum 8 MiB, 5,000 rows, 50,000
            cells. Inputs stay in this local workspace.
          </p>
          <label className="field-label">
            Source name
            <input
              value={sourceName}
              maxLength={80}
              disabled={!!versionSource}
              onChange={(e) => setSourceName(e.target.value)}
            />
          </label>
          <label className="field-label">
            Source format
            <select
              aria-label="Source format"
              value={kind}
              disabled={!!versionSource}
              onChange={(e) => setKind(e.target.value)}
            >
              <option value="csv">CSV</option>
              <option value="jsonl">JSONL</option>
              <option value="sqlite">SQLite snapshot</option>
            </select>
          </label>
          <label className="file-picker">
            Choose snapshot
            <input
              type="file"
              aria-label="Snapshot file"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
            <span>{file?.name ?? "Select a local file"}</span>
          </label>
          <p className="field-help">
            Use appropriate source/field names: metadata can itself be
            sensitive. No directories or remote database credentials are
            accepted.
          </p>
          <div className="dialog-actions">
            <button
              className="button secondary"
              onClick={() => setUpload(false)}
            >
              Cancel
            </button>
            <button
              className="button primary"
              disabled={busy || !file || sourceName.trim().length < 2}
              onClick={() => void submitUpload()}
            >
              Validate & retain snapshot ↗
            </button>
          </div>
        </Dialog>
      )}
      {review && (
        <Dialog title="Review this candidate" close={() => setReview(null)}>
          {error && (
            <p role="alert" className="dialog-error">
              {error}
            </p>
          )}
          <div className="review-context">
            <span className="file-type">{review.r.kind.toUpperCase()}</span>
            <h3>{review.r.name}</h3>
            <p>{review.f.locator}</p>
            <strong>{names[review.f.rule]}</strong>
            <span className="masked">{review.f.masked}</span>
            <small>
              {review.f.matchLength} matched characters · {review.f.field}
            </small>
          </div>
          <p className="dialog-copy">
            Confirm that this pattern is relevant, or dismiss it with a reason.
            This is a review decision about the observed pattern, not identity
            verification.
          </p>
          <label className="field-label">
            Decision
            <select
              aria-label="Decision"
              value={decision}
              onChange={(e) => setDecision(e.target.value)}
            >
              <option value="confirmed">Confirmed pattern</option>
              <option value="dismissed">Dismissed candidate</option>
              <option value="unreviewed">Return to unreviewed</option>
            </select>
          </label>
          <label className="field-label">
            Review note
            <textarea
              aria-label="Review note"
              value={note}
              maxLength={240}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Explain the decision without pasting the original value."
            />
          </label>
          <small className="field-help">
            Notes stay private and are excluded from portable exports.
          </small>
          <div className="dialog-actions">
            <button
              className="button secondary"
              onClick={() => setReview(null)}
            >
              Cancel
            </button>
            <button
              className="button primary"
              disabled={busy || note.trim().length < 8}
              onClick={() => void saveReview()}
            >
              Save exact decision ↗
            </button>
          </div>
        </Dialog>
      )}
    </div>
  );
}
