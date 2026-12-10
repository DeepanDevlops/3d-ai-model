// Input review logic (PB Phase 3 item 6). Pure functions so they can be unit-tested; the
// server re-checks everything (the UI only helps the user get it right first time).

import { api, type ApiResult } from "./api";

export const VIEW_ROLES = ["front", "back", "left", "right", "top", "bottom"] as const;
export type ViewRole = (typeof VIEW_ROLES)[number];
export type Severity = "blocking" | "advisory" | "info";
export type InputMode = "single" | "multi";

export const ACCEPTED_TYPES = ["image/jpeg", "image/png", "image/webp"] as const;
export const MAX_IMAGES = 4;

export type Issue = {
  key: string;
  code: string;
  severity: Severity;
  overridable: boolean;
  message: string;
  action: string;
  image_ids: string[];
};

export type InputImage = {
  id: string;
  view_role: ViewRole | null;
  original_filename: string | null;
  width: number;
  height: number;
  links: { thumbnail: string; normalized: string; original: string; expires_in_seconds: number };
};

export type InputSummary = {
  project_id: string;
  status: "draft" | "confirmed";
  mode: InputMode;
  confirmed_at: string | null;
  images: InputImage[];
  issues: Issue[];
  acknowledged_warnings: string[];
  can_confirm: boolean;
  enhancement: "not_available";
};

/** Issues for one image (single-image keys and pairwise ones that mention it). */
export function issuesForImage(summary: InputSummary, imageId: string): Issue[] {
  return summary.issues.filter((i) => i.image_ids.includes(imageId));
}

/** Issues about the set as a whole (no image attached). */
export function setIssues(summary: InputSummary): Issue[] {
  return summary.issues.filter((i) => i.image_ids.length === 0);
}

/** Roles the given image may take: its own plus any not used by another image. */
export function availableRoles(summary: InputSummary, imageId: string): ViewRole[] {
  const taken = new Set(summary.images.filter((i) => i.id !== imageId).map((i) => i.view_role));
  return VIEW_ROLES.filter((r) => !taken.has(r));
}

export type ConfirmState = {
  blocking: Issue[];
  unacknowledged: Issue[];
  canSubmit: boolean;
};

/** Only advisory issues can be acknowledged (IN-08); blocking issues must be fixed. */
export function confirmState(issues: Issue[], acknowledged: ReadonlySet<string>): ConfirmState {
  const blocking = issues.filter((i) => i.severity === "blocking");
  const unacknowledged = issues.filter((i) => i.severity === "advisory" && !acknowledged.has(i.key));
  return { blocking, unacknowledged, canSubmit: blocking.length === 0 && unacknowledged.length === 0 };
}

export function acknowledgeable(issues: Issue[], acknowledged: ReadonlySet<string>): string[] {
  const advisory = new Set(issues.filter((i) => i.severity === "advisory").map((i) => i.key));
  return [...acknowledged].filter((k) => advisory.has(k)).sort();
}

/** Client-side pre-check for a quick message; the server is authoritative. */
export function precheckFile(file: { type: string; size: number }, maxBytes: number): string | null {
  if (!(ACCEPTED_TYPES as readonly string[]).includes(file.type)) {
    return "Only JPEG, PNG and WebP photos are supported. HEIC photos must be exported as JPEG first.";
  }
  if (file.size > maxBytes) return `This file is larger than ${Math.floor(maxBytes / 1_048_576)} MB.`;
  if (file.size === 0) return "This file is empty.";
  return null;
}

type Ticket = { upload_id: string; upload_url: string; headers: Record<string, string> };
type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

/** Start -> PUT to the signed URL -> complete (server validates and analyses). */
export async function uploadImage(
  projectId: string,
  file: File,
  viewRole: ViewRole | null,
  fetchImpl: FetchLike = fetch,
): Promise<ApiResult<InputImage>> {
  const start = await api<Ticket>(
    `/api/v1/projects/${projectId}/uploads`,
    { method: "POST", body: { content_type: file.type, size_bytes: file.size, filename: file.name } },
    fetchImpl,
  );
  if (!start.ok) return start;
  let put: Response;
  try {
    put = await fetchImpl(start.data.upload_url, {
      method: "PUT",
      body: file,
      headers: start.data.headers,
      credentials: "omit",
    });
  } catch {
    return { ok: false, status: 0, error: { code: "NETWORK_ERROR", message: "The upload was interrupted." } };
  }
  if (!put.ok) {
    return { ok: false, status: put.status, error: { code: `HTTP_${put.status}`, message: "The upload failed." } };
  }
  return api<InputImage>(
    `/api/v1/projects/${projectId}/uploads/${start.data.upload_id}/complete`,
    { method: "POST", body: { view_role: viewRole, filename: file.name.slice(0, 255) } },
    fetchImpl,
  );
}
