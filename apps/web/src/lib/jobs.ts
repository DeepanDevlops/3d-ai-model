// Job types and pure helpers for the job panel (Phase 4B). Every status shown comes from
// the API's persisted state and events: no invented progress percentages.

export type JobStatus =
  | "CREATED"
  | "INPUT_VALIDATION"
  | "QUEUED"
  | "INFERENCE_RUNNING"
  | "GEOMETRY_PROCESSING"
  | "QUALITY_CHECK"
  | "EXPORTING"
  | "SUCCEEDED"
  | "FAILED"
  | "CANCELLED"
  | "EXPIRED";

export type JobEvent = {
  seq: number;
  at: string;
  from_status: JobStatus | null;
  to_status: JobStatus;
  stage: string | null;
  attempt: number | null;
  code: string | null;
};

export type Job = {
  id: string;
  project_id: string;
  status: JobStatus;
  stage: string | null;
  model_id: string;
  model_version: string | null;
  is_mock: boolean;
  route_warnings: { code: string; message: string }[];
  stage_attempts: number;
  max_attempts: number;
  retry_count: number;
  retry_at: string | null;
  error: { code: string; message: string; retryable: boolean } | null;
  dead_lettered: boolean;
  can_cancel: boolean;
  can_retry: boolean;
  settings: { longest_dimension_mm: number };
  created_at: string;
  finished_at: string | null;
  events: JobEvent[];
};

export type QualityCheck = {
  code: string;
  status: "pass" | "warn" | "fail";
  message: string;
  value: number | string | boolean | null;
  limit: number | string | boolean | null;
};

export type QualityReport = {
  gate: string;
  passed: boolean;
  checks: QualityCheck[];
  triangle_count: number;
  vertex_count: number;
  components: number;
  watertight: boolean;
  bounds_mm: [number, number, number];
  repairs: string[];
  units: "mm";
};

export type JobResult = {
  job_id: string;
  status: JobStatus;
  report: QualityReport | null;
  preview_glb_url: string | null;
  print_stl_url: string | null;
  print_stl_bytes: number | null;
  is_mock: boolean;
  notes: string[];
};

export const STATUS_TEXT: Record<JobStatus, string> = {
  CREATED: "Created",
  INPUT_VALIDATION: "Checking inputs",
  QUEUED: "Waiting for a model worker",
  INFERENCE_RUNNING: "Generating the raw mesh",
  GEOMETRY_PROCESSING: "Preparing the mesh for printing",
  QUALITY_CHECK: "Running print checks",
  EXPORTING: "Writing the STL",
  SUCCEEDED: "Done",
  FAILED: "Failed",
  CANCELLED: "Cancelled",
  EXPIRED: "Expired (no worker picked it up in time)",
};

const TERMINAL: ReadonlySet<JobStatus> = new Set(["SUCCEEDED", "FAILED", "CANCELLED", "EXPIRED"]);

export function isTerminal(status: JobStatus): boolean {
  return TERMINAL.has(status);
}

/** Poll quickly while a worker is busy, slower while waiting in a queue, never when done. */
export function pollDelayMs(job: Job): number | null {
  if (isTerminal(job.status)) return null;
  return job.status === "QUEUED" ? 3000 : 1500;
}

export function newIdempotencyKey(random: () => string = () => crypto.randomUUID()): string {
  return `web-${random()}`;
}

export function attemptText(job: Job): string | null {
  if (job.stage_attempts <= 1 || isTerminal(job.status)) return null;
  return `Attempt ${job.stage_attempts} of ${job.max_attempts} for this stage`;
}

export function formatValue(v: QualityCheck["value"]): string {
  if (v === null) return "";
  if (typeof v === "number") return Number.isInteger(v) ? v.toLocaleString("en") : v.toFixed(3);
  return String(v);
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}
