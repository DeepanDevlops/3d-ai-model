"use client";

// Input review (PB Phase 3 item 6): thumbnails, replace/remove, view labels, warnings,
// acknowledgement of advisory warnings only, and confirmation. Every rule is enforced again
// by the API; this screen only explains the state the server reports.

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState, type ChangeEvent } from "react";

import { api, type ApiResult } from "@/lib/api";
import {
  ACCEPTED_TYPES,
  MAX_IMAGES,
  VIEW_ROLES,
  acknowledgeable,
  availableRoles,
  confirmState,
  issuesForImage,
  precheckFile,
  setIssues,
  uploadImage,
  type InputImage,
  type InputMode,
  type InputSummary,
  type Issue,
  type ViewRole,
} from "@/lib/inputs";

const MAX_BYTES = 20 * 1024 * 1024; // mirrors the API default; the server enforces its own value

function IssueList({ issues, acks, onToggle }: { issues: Issue[]; acks: Set<string>; onToggle: (key: string) => void }) {
  if (issues.length === 0) return null;
  return (
    <ul>
      {issues.map((issue) => (
        <li key={issue.key} data-severity={issue.severity}>
          <strong>{issue.severity === "blocking" ? "Must fix" : issue.severity === "advisory" ? "Warning" : "Note"}:</strong>{" "}
          {issue.message} <em>{issue.action}</em>
          {issue.overridable && (
            <label>
              {" "}
              <input type="checkbox" checked={acks.has(issue.key)} onChange={() => onToggle(issue.key)} /> I understand, use it anyway
            </label>
          )}
        </li>
      ))}
    </ul>
  );
}

export function InputReview({ projectId }: { projectId: string }) {
  const [summary, setSummary] = useState<InputSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [acks, setAcks] = useState<Set<string>>(new Set());
  const [mode, setMode] = useState<InputMode>("single");
  const [newRole, setNewRole] = useState<ViewRole | "">("");

  const apply = useCallback((r: ApiResult<InputSummary>) => {
    if (!r.ok) {
      setError(r.error.message);
      return;
    }
    setSummary(r.data);
    setMode(r.data.mode);
    setAcks(new Set(r.data.acknowledged_warnings));
  }, []);

  const load = useCallback(
    async () => apply(await api<InputSummary>(`/api/v1/projects/${projectId}/inputs`)),
    [apply, projectId],
  );

  useEffect(() => {
    let active = true;
    api<InputSummary>(`/api/v1/projects/${projectId}/inputs`).then((r) => {
      if (active) apply(r);
    });
    return () => {
      active = false;
    };
  }, [apply, projectId]);

  const issues = useMemo(() => summary?.issues ?? [], [summary]);
  const state = useMemo(() => confirmState(issues, acks), [issues, acks]);

  async function run(action: () => Promise<{ ok: boolean; error?: { message: string } }>) {
    setBusy(true);
    setError(null);
    const result = await action();
    if (!result.ok && result.error) setError(result.error.message);
    await load();
    setBusy(false);
  }

  async function onFile(event: ChangeEvent<HTMLInputElement>, replace?: InputImage) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const problem = precheckFile(file, MAX_BYTES);
    if (problem) {
      setError(problem);
      return;
    }
    await run(async () => {
      if (replace) {
        // Replace = remove, then upload with the same label.
        const removed = await api(`/api/v1/projects/${projectId}/inputs/${replace.id}`, { method: "DELETE" });
        if (!removed.ok) return removed;
        return uploadImage(projectId, file, replace.view_role);
      }
      return uploadImage(projectId, file, newRole || null);
    });
  }

  const toggle = (key: string) =>
    setAcks((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  if (!summary) {
    return (
      <main>
        <p>{error ?? "Loading…"}</p>
        <Link href="/projects">Back to projects</Link>
      </main>
    );
  }

  const freeRoles = VIEW_ROLES.filter((r) => !summary.images.some((i) => i.view_role === r));

  return (
    <main>
      <p>
        <Link href="/projects">← Projects</Link>
      </p>
      <h1>Reference images</h1>
      <p>
        Add 1 photo (single-image mode) or 2–4 photos of the same object from different sides (multi-view mode).
        Label every photo with the side it shows; upload order is never used to guess. Results depend on input
        quality and are never guaranteed to be exact.
      </p>
      <p>
        Status: <strong>{summary.status === "confirmed" ? "Confirmed" : "Draft"}</strong>
        {summary.confirmed_at && ` (${new Date(summary.confirmed_at).toLocaleString()})`}
      </p>
      {error && <p role="alert">{error}</p>}

      <IssueList issues={setIssues(summary)} acks={acks} onToggle={toggle} />

      {summary.images.map((image) => (
        <section key={image.id} style={{ borderTop: "1px solid #ccc", padding: "8px 0" }}>
          {/* eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL from the API; next/image would proxy and cache it */}
          <img src={image.links.thumbnail} alt={`Uploaded ${image.view_role ?? "unlabelled"} view`} width={160} />
          <p>
            {image.original_filename ?? "image"} · {image.width}×{image.height}px ·{" "}
            <a href={image.links.original}>download original</a>
          </p>
          <label>
            View{" "}
            <select
              value={image.view_role ?? ""}
              disabled={busy}
              onChange={(e) =>
                run(() =>
                  api(`/api/v1/projects/${projectId}/inputs/${image.id}`, {
                    method: "PATCH",
                    body: { view_role: e.target.value || null },
                  }),
                )
              }
            >
              <option value="">(not labelled)</option>
              {availableRoles(summary, image.id).map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </label>{" "}
          <label>
            Replace <input type="file" accept={ACCEPTED_TYPES.join(",")} disabled={busy} onChange={(e) => onFile(e, image)} />
          </label>{" "}
          <button
            type="button"
            disabled={busy}
            onClick={() => run(() => api(`/api/v1/projects/${projectId}/inputs/${image.id}`, { method: "DELETE" }))}
          >
            Remove
          </button>
          <IssueList issues={issuesForImage(summary, image.id)} acks={acks} onToggle={toggle} />
        </section>
      ))}

      {summary.images.length < MAX_IMAGES && (
        <section style={{ borderTop: "1px solid #ccc", padding: "8px 0" }}>
          <h2>Add a photo</h2>
          <label>
            View{" "}
            <select value={newRole} onChange={(e) => setNewRole(e.target.value as ViewRole | "")}>
              <option value="">(label later)</option>
              {freeRoles.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </label>{" "}
          <input type="file" accept={ACCEPTED_TYPES.join(",")} disabled={busy} onChange={(e) => onFile(e)} />
          <p>JPEG, PNG or WebP, up to 20 MB. Photos are checked on the server before they are accepted.</p>
        </section>
      )}

      <section style={{ borderTop: "1px solid #ccc", padding: "8px 0" }}>
        <h2>Confirm inputs</h2>
        <p>
          Image enhancement is not available: your photos are used as uploaded (after orientation correction). The
          original file is always kept unchanged.
        </p>
        <label>
          <input type="radio" name="mode" checked={mode === "single"} onChange={() => setMode("single")} /> Single image
        </label>{" "}
        <label>
          <input type="radio" name="mode" checked={mode === "multi"} onChange={() => setMode("multi")} /> Multi-view (2–4)
        </label>
        <p>
          {state.blocking.length > 0 && `${state.blocking.length} problem(s) must be fixed. `}
          {state.unacknowledged.length > 0 && `${state.unacknowledged.length} warning(s) need your acknowledgement.`}
        </p>
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            run(() =>
              api(`/api/v1/projects/${projectId}/inputs/confirm`, {
                method: "POST",
                body: { mode, acknowledged_warnings: acknowledgeable(issues, acks) },
              }),
            )
          }
        >
          Confirm inputs
        </button>
      </section>
    </main>
  );
}
