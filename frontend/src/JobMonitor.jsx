import React, { useEffect, useState } from "react";
import { api } from "./api.js";

const TERMINAL = new Set(["done", "error"]);

function elapsedMs(job, now) {
  const start = Date.parse(job.created_at);
  if (Number.isNaN(start)) return null;
  const end = job.finished_at ? Date.parse(job.finished_at) : now;
  return Math.max(0, (Number.isNaN(end) ? now : end) - start);
}

function formatElapsed(ms) {
  if (ms == null) return "—";
  const s = Math.floor(ms / 1000);
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
}

function StatusTag({ status }) {
  const cls = status === "error" ? "red" : status === "done" ? "green" : "";
  return <span className={`tag ${cls}`}>{status ?? "unknown"}</span>;
}

/**
 * Non-blocking job monitor. Polls `/api/jobs` and, when a job id is supplied,
 * `/api/jobs/{id}` on a self-scheduling timeout (never overlapping requests,
 * never holding the UI). Errors are rendered verbatim from the durable Job row.
 */
export default function JobMonitor({ jobId, onTerminal }) {
  const [jobs, setJobs] = useState([]);
  const [focus, setFocus] = useState(null);
  const [pollError, setPollError] = useState("");
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    let cancelled = false;
    let timer = null;
    let notified = false;

    const load = async () => {
      let focused = null;
      try {
        const res = await fetch("/api/jobs?limit=20");
        if (!res.ok) throw new Error(`jobs list failed: HTTP ${res.status}`);
        const list = await res.json();
        if (cancelled) return;
        setJobs(Array.isArray(list) ? list : []);
        setPollError("");

        if (jobId) {
          try {
            focused = await api.job(jobId);
          } catch (e) {
            // A just-queued job may not be visible for one poll; keep the id and retry.
            focused = null;
          }
          if (cancelled) return;
          setFocus(focused);
          if (focused && TERMINAL.has(focused.status) && !notified) {
            notified = true;
            if (onTerminal) onTerminal(focused);
          }
        } else {
          setFocus(null);
        }
      } catch (e) {
        if (!cancelled) setPollError(e.message || String(e));
      } finally {
        if (!cancelled) {
          const done = focused && TERMINAL.has(focused.status);
          timer = setTimeout(load, done ? 4000 : 1000);
        }
      }
    };

    load();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [jobId, onTerminal]);

  return (
    <section className="card" aria-live="polite">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3>Job monitor</h3>
        <span className="small muted">polls /api/jobs · non-blocking</span>
      </div>

      {pollError && <p className="small" style={{ color: "#b42318" }}>poll error: {pollError}</p>}

      {jobId && (
        <div className="card" style={{ marginTop: 8 }}>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <strong>Selected job</strong>
            <code className="small">{jobId}</code>
            {focus ? <StatusTag status={focus.status} /> : <span className="small muted">waiting…</span>}
            {focus?.kind === "video" && <span className="tag green">AI-GENERATED</span>}
          </div>
          {focus && (
            <div className="small" style={{ marginTop: 6 }}>
              <div>elapsed: {formatElapsed(elapsedMs(focus, now))}</div>
              <div>kind: {focus.kind ?? "—"} · actor: {focus.actor ?? "—"}</div>
              {focus.error && (
                <pre style={{ whiteSpace: "pre-wrap", color: "#b42318" }}>{focus.error}</pre>
              )}
              {focus.result && (
                <pre style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(focus.result, null, 2)}</pre>
              )}
            </div>
          )}
        </div>
      )}

      <div className="job-table-wrap">
      <table style={{ width: "100%", marginTop: 8 }}>
        <thead>
          <tr><th>Job</th><th>Kind</th><th>State</th><th>Elapsed</th><th>Error</th></tr>
        </thead>
        <tbody>
          {jobs.length === 0 && (
            <tr><td colSpan={5} className="muted small">No jobs yet.</td></tr>
          )}
          {jobs.map((job) => (
            <tr key={job.id}>
              <td><code className="small">{String(job.id).slice(0, 8)}…</code></td>
              <td className="small">
                {job.kind}
                {job.kind === "video" && <span className="tag green" style={{ marginLeft: 6 }}>AI-GENERATED</span>}
              </td>
              <td><StatusTag status={job.status} /></td>
              <td className="small">{formatElapsed(elapsedMs(job, now))}</td>
              <td className="small" style={{ maxWidth: 320, overflowWrap: "anywhere" }}>
                {job.error ? <span style={{ color: "#b42318" }}>{job.error}</span> : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
    </section>
  );
}
