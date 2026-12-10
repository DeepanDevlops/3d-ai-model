import { describe, expect, it } from "vitest";

import { fetchHealth, parseHealthReport } from "./health";

const valid = {
  status: "degraded",
  version: "0.1.0",
  components: [
    { name: "postgres", status: "ok", detail: null },
    { name: "worker:inference", status: "degraded", detail: "no live heartbeat" },
  ],
};

function fakeFetch(body: unknown, status = 200): typeof fetch {
  return (async () => new Response(JSON.stringify(body), { status })) as typeof fetch;
}

describe("parseHealthReport", () => {
  it("accepts a valid report", () => {
    expect(parseHealthReport(valid)?.components).toHaveLength(2);
  });

  it.each([
    null,
    "ok",
    { ...valid, status: "great" },
    { ...valid, components: [{ name: "x", status: "fine" }] },
    { status: "ok", components: [] },
  ])("rejects malformed input %#", (input) => {
    expect(parseHealthReport(input)).toBeNull();
  });
});

describe("fetchHealth", () => {
  it("returns the report even when the API answers 503", async () => {
    const down = { status: "down", version: "0.1.0", components: [{ name: "postgres", status: "down" }] };
    const result = await fetchHealth("http://api", fakeFetch(down, 503));
    expect(result).toEqual({
      kind: "report",
      report: { ...down, components: [{ name: "postgres", status: "down", detail: null }] },
    });
  });

  it("reports unreachable on network failure", async () => {
    const failing = (async () => {
      throw new TypeError("fetch failed");
    }) as typeof fetch;
    expect(await fetchHealth("http://api", failing)).toEqual({
      kind: "unreachable",
      reason: "API is not reachable",
    });
  });

  it("reports unexpected bodies instead of trusting them", async () => {
    expect((await fetchHealth("http://api", fakeFetch({ hello: 1 }))).kind).toBe("unreachable");
  });
});
