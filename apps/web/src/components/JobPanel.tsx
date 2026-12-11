"use client";

// Start a job, follow its persisted state, cancel or retry it, and see the result:
// quality checks, the 3D preview and the STL download (Phase 4B). Status and history come
// from the API's job events. Nothing here estimates progress.

import { useCallback, useEffect, useState } from "react";

import { MeshViewer } from "@/components/MeshViewer";
import { api } from "@/lib/api";
import {
  STATUS_TEXT,
  attemptText,
  formatBytes,
  formatValue,
  isTerminal,
  newIdempotencyKey,
  pollDelayMs,
  type Job,
  type JobResult,
} from "@/lib/jobs";

const SELECTION = { purpose: "3D_PRINT", structure: "SINGLE_MESH" };

function Result({ jobId }: { jobId: string }) {
  const [result, setResult] = useState<JobResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void api<JobResult>(`/api/v1/jobs/${jobId}/result`).then((r) => {
      if (r.ok) setResult(r.data);
      else setError(r.error.message);
    });
  }, [jobId]);

  if (error) return <p role="alert">{error}</p>;
  if (!result) return <p>Loading result…</p>;
  const report = result.report;
  return (
    <div>
      {result.notes.map((n) => (
        <p key={n}>
          <small>{n}</small>
        </p>
      ))}
      {result.preview_glb_url && <MeshViewer url={result.preview_glb_url} label="3D preview of the print mesh" />}
      {result.print_stl_url && (
        <p>
          <a href={result.print_stl_url} download>
            Download STL
          </a>{" "}
          ({formatBytes(result.print_stl_bytes ?? 0)}, binary, millimetres)
        </p>
      )}
      {report && (
        <>
          <h4>
            Print checks ({report.gate}): {report.passed ? "passed" : "not printable"}
          </h4>
          <p>
            Size {report.bounds_mm.map((d) => d.toFixed(1)).join(" × ")} mm,{" "}
            {report.triangle_count.toLocaleString("en")} triangles, {report.components} part
            {report.components === 1 ? "" : "s"}.
          </p>
          <table>
            <thead>
              <tr>
                <th>Check</th>
                <th>Result</th>
                <th>Value</th>
                <th>Limit</th>
              </tr>
            </thead>
            <tbody>
              {report.checks.map((c) => (
                <tr key={c.code}>
                  <td title={c.code}>{c.message}</td>
                  <td>{c.status}</td>
                  <td>{formatValue(c.value)}</td>
                  <td>{formatValue(c.limit)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {report.repairs.length > 0 && (
            <details>
              <summary>Changes made to the raw mesh ({report.repairs.length})</summary>
              <ol>
                {report.repairs.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ol>
              <small>The raw model output is kept unchanged.</small>
            </details>
          )}
        </>
      )}
    </div>
  );
}

export function JobPanel({ projectId }: { projectId: string }) {
  const [job, setJob] = useState<Job | null>(null);
  const [size, setSize] = useState(50);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (id: string) => {
    const r = await api<Job>(`/api/v1/jobs/${id}`);
    if (r.ok) setJob(r.data);
    else setError(r.error.message);
  }, []);

  // After a refresh, pick up the project's latest job from the server.
  useEffect(() => {
    void api<{ items: Job[] }>(`/api/v1/projects/${projectId}/jobs`).then((r) => {
      if (r.ok && r.data.items[0]) void load(r.data.items[0].id);
    });
  }, [projectId, load]);

  useEffect(() => {
    if (!job) return;
    const delay = pollDelayMs(job);
    if (delay === null) return;
    const timer = setTimeout(() => void load(job.id), delay);
    return () => clearTimeout(timer);
  }, [job, load]);

  async function act(path: string, init: Parameters<typeof api>[1]) {
    setBusy(true);
    setError(null);
    const r = await api<Job>(path, init);
    setBusy(false);
    if (r.ok) setJob(r.data);
    else setError(r.error.message);
  }

  const start = () =>
    act(`/api/v1/projects/${projectId}/jobs`, {
      method: "POST",
      body: { ...SELECTION, settings: { longest_dimension_mm: size } },
      headers: { "Idempotency-Key": newIdempotencyKey() },
    });

  const running = job !== null && !isTerminal(job.status);
  const attempts = job ? attemptText(job) : null;

  return (
    <section aria-label="Generation job">
      <h2>Generate</h2>
      <label>
        Longest side (mm){" "}
        <input
          type="number"
          min={1}
          max={1000}
          value={size}
          onChange={(e) => setSize(Number(e.target.value))}
        />
      </label>{" "}
      <button type="button" disabled={busy || running || !(size >= 1 && size <= 1000)} onClick={() => void start()}>
        Start 3D print job
      </button>
      {error && <p role="alert">{error}</p>}
      {job && (
        <div aria-live="polite">
          <h3>
            {STATUS_TEXT[job.status]}
            {running && "…"}
          </h3>
          <p>
            Engine <code>{job.model_id}</code>
            {job.model_version ? ` ${job.model_version}` : ""}
            {job.is_mock && <strong> (development mock, not AI)</strong>}
          </p>
          {attempts && <p>{attempts}</p>}
          {job.error && (
            <p role="alert">
              {job.error.message} <code>{job.error.code}</code>
            </p>
          )}
          {job.can_cancel && (
            <button type="button" disabled={busy} onClick={() => void act(`/api/v1/jobs/${job.id}/cancel`, { method: "POST" })}>
              Cancel
            </button>
          )}
          {job.can_retry && (
            <button type="button" disabled={busy} onClick={() => void act(`/api/v1/jobs/${job.id}/retry`, { method: "POST" })}>
              Retry
            </button>
          )}
          <details>
            <summary>History ({job.events.length})</summary>
            <ol>
              {job.events.map((e) => (
                <li key={e.seq}>
                  {new Date(e.at).toLocaleTimeString()} {STATUS_TEXT[e.to_status]}
                  {e.code ? ` (${e.code})` : ""}
                </li>
              ))}
            </ol>
          </details>
          {(job.status === "SUCCEEDED" || job.error?.code === "PRINT_GATE_FAILED") && <Result jobId={job.id} />}
        </div>
      )}
    </section>
  );
}
