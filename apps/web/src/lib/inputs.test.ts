import { describe, expect, it, vi } from "vitest";

import { parseError } from "./api";
import {
  acknowledgeable,
  availableRoles,
  confirmState,
  issuesForImage,
  precheckFile,
  setIssues,
  uploadImage,
  type InputSummary,
  type Issue,
} from "./inputs";

const issue = (key: string, severity: Issue["severity"], image_ids: string[] = []): Issue => ({
  key,
  code: key.split(":").at(-1) ?? key,
  severity,
  overridable: severity === "advisory",
  message: "m",
  action: "a",
  image_ids,
});

const image = (id: string, view_role: InputSummary["images"][number]["view_role"]) => ({
  id,
  view_role,
  original_filename: null,
  width: 1024,
  height: 768,
  links: { thumbnail: "t", normalized: "n", original: "o", expires_in_seconds: 300 },
});

const summary: InputSummary = {
  project_id: "p",
  status: "draft",
  mode: "multi",
  confirmed_at: null,
  images: [image("a", "front"), image("b", null)],
  issues: [
    issue("a:IMAGE_BLURRY", "advisory", ["a"]),
    issue("b:VIEW_ROLE_MISSING", "blocking", ["b"]),
    issue("set:POSSIBLY_MIRRORED:a:b", "advisory", ["a", "b"]),
    issue("set:NO_IMAGES", "blocking"),
  ],
  acknowledged_warnings: [],
  can_confirm: false,
  enhancement: "not_available",
};

describe("input review logic", () => {
  it("groups issues per image and for the set", () => {
    expect(issuesForImage(summary, "a").map((i) => i.key)).toEqual(["a:IMAGE_BLURRY", "set:POSSIBLY_MIRRORED:a:b"]);
    expect(setIssues(summary).map((i) => i.key)).toEqual(["set:NO_IMAGES"]);
  });

  it("offers only roles not used by another image", () => {
    expect(availableRoles(summary, "b")).toEqual(["back", "left", "right", "top", "bottom"]);
    expect(availableRoles(summary, "a")).toContain("front");
  });

  it("never lets blocking issues be acknowledged away", () => {
    const acks = new Set(["a:IMAGE_BLURRY", "set:POSSIBLY_MIRRORED:a:b", "b:VIEW_ROLE_MISSING"]);
    const state = confirmState(summary.issues, acks);
    expect(state.canSubmit).toBe(false);
    expect(state.blocking).toHaveLength(2);
    expect(state.unacknowledged).toHaveLength(0);
    expect(acknowledgeable(summary.issues, acks)).toEqual(["a:IMAGE_BLURRY", "set:POSSIBLY_MIRRORED:a:b"]);
  });

  it("requires every advisory to be acknowledged", () => {
    const advisoryOnly = summary.issues.filter((i) => i.severity === "advisory");
    expect(confirmState(advisoryOnly, new Set()).canSubmit).toBe(false);
    expect(confirmState(advisoryOnly, new Set(advisoryOnly.map((i) => i.key))).canSubmit).toBe(true);
  });

  it("prechecks type and size", () => {
    expect(precheckFile({ type: "image/heic", size: 10 }, 100)).toMatch(/HEIC/);
    expect(precheckFile({ type: "image/png", size: 101 }, 100)).toMatch(/larger/);
    expect(precheckFile({ type: "image/webp", size: 10 }, 100)).toBeNull();
  });

  it("reads the API error envelope", () => {
    expect(parseError(409, { error: { code: "DUPLICATE_IMAGE", message: "dup" } })).toEqual({
      code: "DUPLICATE_IMAGE",
      message: "dup",
    });
    expect(parseError(500, "nope").code).toBe("HTTP_500");
  });
});

describe("uploadImage", () => {
  it("starts, PUTs to the signed URL without cookies, then completes", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    const fetchImpl = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (url.endsWith("/uploads")) {
        return new Response(
          JSON.stringify({ upload_id: "u1", upload_url: "http://api/u1?sig", headers: { "Content-Type": "image/png" } }),
          { status: 201 },
        );
      }
      if (url.startsWith("http://api/")) return new Response(null, { status: 204 });
      return new Response(JSON.stringify(image("i1", "front")), { status: 201 });
    });
    const file = new File([new Uint8Array([1, 2, 3])], "x.png", { type: "image/png" });
    const result = await uploadImage("p1", file, "front", fetchImpl);
    expect(result.ok).toBe(true);
    expect(calls.map((c) => c.init?.method)).toEqual(["POST", "PUT", "POST"]);
    expect(calls[1]?.init?.credentials).toBe("omit");
    expect(JSON.parse(String(calls[2]?.init?.body))).toEqual({ view_role: "front", filename: "x.png" });
  });

  it("stops when the server rejects the file", async () => {
    const fetchImpl = vi.fn(async (url: string) =>
      url.endsWith("/uploads")
        ? new Response(JSON.stringify({ upload_id: "u", upload_url: "http://api/u", headers: {} }), { status: 201 })
        : url.startsWith("http://api/")
          ? new Response(null, { status: 204 })
          : new Response(JSON.stringify({ error: { code: "CORRUPT_IMAGE", message: "bad" } }), { status: 422 }),
    );
    const file = new File([new Uint8Array([1])], "x.jpg", { type: "image/jpeg" });
    const result = await uploadImage("p", file, null, fetchImpl);
    expect(result).toEqual({ ok: false, status: 422, error: { code: "CORRUPT_IMAGE", message: "bad" } });
  });
});
