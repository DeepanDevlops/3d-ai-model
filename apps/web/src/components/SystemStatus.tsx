import type { HealthResult } from "@/lib/health";

const LABEL = { ok: "OK", degraded: "Degraded", down: "Down" } as const;

/** Shows the real backend readiness report. No invented states: it renders what the API says. */
export function SystemStatus({ result }: { result: HealthResult }) {
  if (result.kind === "unreachable") {
    return (
      <section aria-labelledby="status-heading">
        <h2 id="status-heading">System status</h2>
        <p role="status">{result.reason}</p>
      </section>
    );
  }
  const { report } = result;
  return (
    <section aria-labelledby="status-heading">
      <h2 id="status-heading">System status</h2>
      <p role="status">
        API {report.version}: {LABEL[report.status]}
      </p>
      <ul>
        {report.components.map((c) => (
          <li key={c.name}>
            {c.name}: {LABEL[c.status]}
            {c.detail ? ` (${c.detail})` : null}
          </li>
        ))}
      </ul>
    </section>
  );
}
