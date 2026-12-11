import { describe, expect, it } from "vitest";

import { defaultSelection, optionLabel, structuresFor, type Profiles } from "./routing";

const PROFILES: Profiles = {
  purposes: [
    { purpose: "3D_PRINT", label: "3D printing", description: "", availability: "experimental", structures: ["SINGLE_MESH", "SEPARATE_PARTS"], note: "" },
    { purpose: "GAMING_REALTIME", label: "Gaming", description: "", availability: "planned", structures: ["SINGLE_MESH", "ARTICULATED_ASSEMBLY"], note: "" },
  ],
  structures: [
    { structure: "SINGLE_MESH", label: "Single mesh", description: "", availability: "experimental", note: "" },
    { structure: "SEPARATE_PARTS", label: "Separate parts", description: "", availability: "planned", note: "" },
    { structure: "ARTICULATED_ASSEMBLY", label: "Articulated", description: "", availability: "planned", note: "" },
  ],
};

describe("routing helpers", () => {
  it("labels planned options honestly", () => {
    expect(optionLabel({ label: "Gaming", availability: "planned" })).toBe("Gaming (planned, not available yet)");
    expect(optionLabel({ label: "3D printing", availability: "experimental" })).toBe("3D printing (experimental)");
  });

  it("offers only the structures a purpose allows", () => {
    expect(structuresFor(PROFILES, "3D_PRINT").map((s) => s.structure)).toEqual(["SINGLE_MESH", "SEPARATE_PARTS"]);
    expect(structuresFor(PROFILES, "GAMING_REALTIME").map((s) => s.structure)).toEqual(["SINGLE_MESH", "ARTICULATED_ASSEMBLY"]);
    expect(structuresFor(PROFILES, "NOPE")).toEqual([]);
  });

  it("defaults to a routable pair", () => {
    expect(defaultSelection(PROFILES)).toEqual({ purpose: "3D_PRINT", structure: "SINGLE_MESH" });
  });

  it("falls back to the first pair when nothing is routable", () => {
    const planned: Profiles = {
      purposes: PROFILES.purposes.map((p) => ({ ...p, availability: "planned" })),
      structures: PROFILES.structures,
    };
    expect(defaultSelection(planned)).toEqual({ purpose: "3D_PRINT", structure: "SINGLE_MESH" });
    expect(defaultSelection({ purposes: [], structures: [] })).toBeNull();
  });
});
