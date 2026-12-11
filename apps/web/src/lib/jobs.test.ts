import { describe, expect, it } from "vitest";

import { attemptText, formatBytes, formatValue, isTerminal, newIdempotencyKey, pollDelayMs, STATUS_TEXT, type Job } from "./jobs";

const JOB: Job = {
  id: "j",
  project_id: "p",
  status: "QUEUED",
  stage: "inference",
  model_id: "mock-cube",
  model_version: null,
  is_mock: true,
  route_warnings: [],
  stage_attempts: 0,
  max_attempts: 3,
  retry_count: 0,
  retry_at: null,
  error: null,
  dead_lettered: false,
  can_cancel: true,
  can_retry: false,
  settings: { longest_dimension_mm: 50 },
  created_at: "",
  finished_at: null,
  events: [],
};

describe("job helpers", () => {
  it("stops polling once the job is finished", () => {
    expect(pollDelayMs(JOB)).toBe(3000);
    expect(pollDelayMs({ ...JOB, status: "INFERENCE_RUNNING" })).toBe(1500);
    for (const s of ["SUCCEEDED", "FAILED", "CANCELLED", "EXPIRED"] as const) {
      expect(isTerminal(s)).toBe(true);
      expect(pollDelayMs({ ...JOB, status: s })).toBeNull();
    }
  });

  it("has a text for every status", () => {
    expect(Object.keys(STATUS_TEXT)).toHaveLength(11);
  });

  it("mentions attempts only on a retry of a running stage", () => {
    expect(attemptText({ ...JOB, stage_attempts: 1 })).toBeNull();
    expect(attemptText({ ...JOB, stage_attempts: 2 })).toBe("Attempt 2 of 3 for this stage");
    expect(attemptText({ ...JOB, stage_attempts: 2, status: "FAILED" })).toBeNull();
  });

  it("makes a fresh idempotency key per submission", () => {
    expect(newIdempotencyKey(() => "abc")).toBe("web-abc");
    expect(newIdempotencyKey()).not.toBe(newIdempotencyKey());
  });

  it("formats measurements", () => {
    expect(formatValue(null)).toBe("");
    expect(formatValue(12000)).toBe("12,000");
    expect(formatValue(49.99999)).toBe("50.000");
    expect(formatValue("(1, 2, 3)")).toBe("(1, 2, 3)");
    expect(formatBytes(684)).toBe("684 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
  });
});
