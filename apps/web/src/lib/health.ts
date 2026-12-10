/**
 * Reads the API readiness report. The shape mirrors
 * packages/contracts/schemas/health_report.schema.json. TS types will be generated from
 * the schemas once the web app consumes more contracts (Phase 2+); until then the
 * runtime guard below rejects anything that does not match.
 */

export type HealthStatus = "ok" | "degraded" | "down";

export interface ComponentHealth {
  name: string;
  status: HealthStatus;
  detail?: string | null;
}

export interface HealthReport {
  status: HealthStatus;
  version: string;
  components: ComponentHealth[];
}

export type HealthResult =
  | { kind: "report"; report: HealthReport }
  | { kind: "unreachable"; reason: string };

const STATUSES: readonly string[] = ["ok", "degraded", "down"];

function isStatus(value: unknown): value is HealthStatus {
  return typeof value === "string" && STATUSES.includes(value);
}

export function parseHealthReport(value: unknown): HealthReport | null {
  if (typeof value !== "object" || value === null) return null;
  const v = value as Record<string, unknown>;
  if (!isStatus(v.status) || typeof v.version !== "string" || !Array.isArray(v.components)) {
    return null;
  }
  const components: ComponentHealth[] = [];
  for (const c of v.components) {
    if (typeof c !== "object" || c === null) return null;
    const comp = c as Record<string, unknown>;
    if (typeof comp.name !== "string" || !isStatus(comp.status)) return null;
    const detail = typeof comp.detail === "string" ? comp.detail : null;
    components.push({ name: comp.name, status: comp.status, detail });
  }
  return { status: v.status, version: v.version, components };
}

export async function fetchHealth(
  apiBaseUrl: string,
  fetchImpl: typeof fetch = fetch,
): Promise<HealthResult> {
  try {
    // 503 still carries a valid report body describing what is down.
    const res = await fetchImpl(`${apiBaseUrl}/api/v1/health/ready`, { cache: "no-store" });
    const report = parseHealthReport(await res.json());
    return report
      ? { kind: "report", report }
      : { kind: "unreachable", reason: "Unexpected response from API" };
  } catch {
    return { kind: "unreachable", reason: "API is not reachable" };
  }
}
