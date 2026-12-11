"use client";

// Purpose and structure selection with the recommended route and its explanation
// (PB Phase 4, PRD §1.3). A preview only: nothing is queued; the job panel starts jobs.

import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import {
  OUTCOME_TEXT,
  defaultSelection,
  optionLabel,
  structuresFor,
  type Profiles,
  type Reason,
  type RouteDecision,
} from "@/lib/routing";

function Reasons({ items }: { items: Reason[] }) {
  if (items.length === 0) return null;
  return (
    <ul>
      {items.map((r) => (
        <li key={r.code}>
          <code>{r.code}</code> {r.message}
        </li>
      ))}
    </ul>
  );
}

export function RoutePreview({ projectId }: { projectId: string }) {
  const [profiles, setProfiles] = useState<Profiles | null>(null);
  const [purpose, setPurpose] = useState("");
  const [structure, setStructure] = useState("");
  const [decision, setDecision] = useState<RouteDecision | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void api<Profiles>("/api/v1/routing/profiles").then((r) => {
      if (!r.ok) return setError(r.error.message);
      setProfiles(r.data);
      const initial = defaultSelection(r.data);
      if (initial) {
        setPurpose(initial.purpose);
        setStructure(initial.structure);
      }
    });
  }, []);

  if (!profiles) return <section aria-label="Generation route">{error ?? "Loading purposes…"}</section>;

  const structures = structuresFor(profiles, purpose);
  const selectedPurpose = profiles.purposes.find((p) => p.purpose === purpose);

  async function check() {
    setBusy(true);
    setError(null);
    const r = await api<RouteDecision>(`/api/v1/projects/${projectId}/routing/preview`, {
      method: "POST",
      body: { purpose, structure },
    });
    setBusy(false);
    if (r.ok) setDecision(r.data);
    else setError(r.error.message);
  }

  return (
    <section aria-label="Generation route">
      <h2>Purpose and structure</h2>
      <label>
        Purpose{" "}
        <select
          value={purpose}
          onChange={(e) => {
            setPurpose(e.target.value);
            setStructure(structuresFor(profiles, e.target.value)[0]?.structure ?? "");
            setDecision(null);
          }}
        >
          {profiles.purposes.map((p) => (
            <option key={p.purpose} value={p.purpose}>
              {optionLabel(p)}
            </option>
          ))}
        </select>
      </label>{" "}
      <label>
        Structure{" "}
        <select
          value={structure}
          onChange={(e) => {
            setStructure(e.target.value);
            setDecision(null);
          }}
        >
          {structures.map((s) => (
            <option key={s.structure} value={s.structure}>
              {optionLabel(s)}
            </option>
          ))}
        </select>
      </label>
      {selectedPurpose && (
        <p>
          {selectedPurpose.description} <em>{selectedPurpose.note}</em>
        </p>
      )}
      <button type="button" disabled={busy || !structure} onClick={() => void check()}>
        Check route
      </button>
      {error && <p role="alert">{error}</p>}
      {decision && (
        <div aria-live="polite">
          <h3>{OUTCOME_TEXT[decision.outcome]}</h3>
          {decision.primary && (
            <p>
              Engine: <strong>{decision.primary}</strong>
              {decision.fallback ? `, fallback: ${decision.fallback}` : ", no fallback"}
            </p>
          )}
          <Reasons items={decision.reasons} />
          {decision.warnings.length > 0 && (
            <>
              <h4>Warnings</h4>
              <Reasons items={decision.warnings} />
            </>
          )}
          {decision.excluded.length > 0 && (
            <details>
              <summary>Engines not used ({decision.excluded.length})</summary>
              <ul>
                {decision.excluded.map((e) => (
                  <li key={e.model_id}>
                    {e.model_id}: {e.reasons.map((r) => r.message).join(" ")}
                  </li>
                ))}
              </ul>
            </details>
          )}
          <p>
            <small>Preview only. The job router decides again when you start a job.</small>
          </p>
        </div>
      )}
    </section>
  );
}
