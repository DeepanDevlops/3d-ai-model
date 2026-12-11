// Purpose/structure selection and route preview (PB Phase 4). Pure helpers so they can be
// unit-tested; the API makes every decision and explains it, the UI only presents it.

export type Availability = "verified" | "experimental" | "planned";
export type Outcome = "ROUTED" | "NEED_MORE_INPUT" | "UNSUPPORTED" | "UNAVAILABLE";

export type PurposeProfile = {
  purpose: string;
  label: string;
  description: string;
  availability: Availability;
  structures: string[];
  note: string;
};

export type StructureProfile = {
  structure: string;
  label: string;
  description: string;
  availability: Availability;
  note: string;
};

export type Profiles = { purposes: PurposeProfile[]; structures: StructureProfile[] };

export type Reason = { code: string; message: string };

export type RouteDecision = {
  outcome: Outcome;
  preview: true;
  purpose: string;
  structure: string;
  primary: string | null;
  fallback: string | null;
  reasons: Reason[];
  warnings: Reason[];
  ranked: {
    model_id: string;
    benchmark_score: number | null;
    benchmark_version: string | null;
    queue_age_seconds: number | null;
    est_runtime_max_seconds: number | null;
    is_mock: boolean;
  }[];
  excluded: { model_id: string; reasons: Reason[] }[];
  hidden_exclusions: number;
};

const AVAILABILITY_TEXT: Record<Availability, string> = {
  verified: "",
  experimental: " (experimental)",
  planned: " (planned, not available yet)",
};

export function optionLabel(p: { label: string; availability: Availability }): string {
  return p.label + AVAILABILITY_TEXT[p.availability];
}

/** Structures offered for a purpose, in the server's order. */
export function structuresFor(profiles: Profiles, purpose: string): StructureProfile[] {
  const allowed = new Set(profiles.purposes.find((p) => p.purpose === purpose)?.structures ?? []);
  return profiles.structures.filter((s) => allowed.has(s.structure));
}

/** The first routable purpose and structure, so the form opens on something that can work. */
export function defaultSelection(profiles: Profiles): { purpose: string; structure: string } | null {
  const routable = (a: Availability) => a !== "planned";
  for (const p of profiles.purposes.filter((x) => routable(x.availability))) {
    const s = structuresFor(profiles, p.purpose).find((x) => routable(x.availability));
    if (s) return { purpose: p.purpose, structure: s.structure };
  }
  const first = profiles.purposes[0];
  if (!first) return null;
  const s = structuresFor(profiles, first.purpose)[0];
  return s ? { purpose: first.purpose, structure: s.structure } : null;
}

export const OUTCOME_TEXT: Record<Outcome, string> = {
  ROUTED: "An engine can take this request",
  NEED_MORE_INPUT: "More or better input is needed",
  UNSUPPORTED: "Not supported yet",
  UNAVAILABLE: "Temporarily unavailable",
};
