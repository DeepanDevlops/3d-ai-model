"""Purpose and structure profiles and what the product can deliver today (D-05, D-44).

Availability is stated honestly:
- ``experimental``: routing works, but the downstream pipeline (jobs, print checks, export)
  is not built and verified yet. 3D_PRINT + SINGLE_MESH, the MVP target, is here.
- ``planned``: on the roadmap, not routable. The router answers UNSUPPORTED.

Nothing is ``verified`` until its phase gate passes (Phase 9 for purpose validation).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from image2mesh_contracts import Purpose, Structure

Availability = Literal["verified", "experimental", "planned"]


@dataclass(frozen=True)
class PurposeProfile:
    purpose: Purpose
    label: str
    description: str
    availability: Availability
    required_outputs: frozenset[str]
    structures: tuple[Structure, ...]
    note: str


@dataclass(frozen=True)
class StructureProfile:
    structure: Structure
    label: str
    description: str
    availability: Availability
    note: str


_ALL_STRUCTURES = tuple(Structure)
_PLANNED_PURPOSE = "Planned. Needs a compatible engine and a validated pipeline for this purpose."

PURPOSES: dict[Purpose, PurposeProfile] = {
    p.purpose: p
    for p in (
        PurposeProfile(
            Purpose.PRINT_3D,
            "3D printing",
            "A closed, printable mesh delivered as binary STL. STL holds geometry only.",
            "experimental",
            frozenset({"mesh"}),
            (Structure.SINGLE_MESH, Structure.SEPARATE_PARTS, Structure.HYBRID_ASSEMBLY),
            "MVP target. Routing works; generation, print checks and STL export are built in "
            "later phases and are not available yet.",
        ),
        PurposeProfile(
            Purpose.GAMING_REALTIME,
            "Gaming / real-time",
            "Game-ready mesh with reasonable polygon budget and materials (GLB).",
            "planned",
            frozenset({"glb"}),
            _ALL_STRUCTURES,
            _PLANNED_PURPOSE,
        ),
        PurposeProfile(
            Purpose.WEBSITE_GLTF,
            "Website (glTF)",
            "Lightweight GLB/glTF for web viewers.",
            "planned",
            frozenset({"glb"}),
            (Structure.SINGLE_MESH, Structure.SEPARATE_PARTS, Structure.HYBRID_ASSEMBLY),
            _PLANNED_PURPOSE,
        ),
        PurposeProfile(
            Purpose.ANIMATION_RIGGING,
            "Animation / rigging",
            "Clean, deformable topology with articulated parts.",
            "planned",
            frozenset({"glb"}),
            _ALL_STRUCTURES,
            _PLANNED_PURPOSE,
        ),
        PurposeProfile(
            Purpose.AR_VR,
            "AR / VR",
            "Real-time asset at real-world scale for AR/VR viewers.",
            "planned",
            frozenset({"glb"}),
            (Structure.SINGLE_MESH, Structure.SEPARATE_PARTS, Structure.HYBRID_ASSEMBLY),
            _PLANNED_PURPOSE,
        ),
        PurposeProfile(
            Purpose.GENERAL_EDITABLE,
            "General editable",
            "A structured mesh for further editing in 3D software.",
            "planned",
            frozenset({"mesh"}),
            (Structure.SINGLE_MESH, Structure.SEPARATE_PARTS, Structure.HYBRID_ASSEMBLY),
            _PLANNED_PURPOSE,
        ),
    )
}

_PLANNED_STRUCTURE = "Planned for the parts and assembly phase (Phase 8)."

STRUCTURES: dict[Structure, StructureProfile] = {
    s.structure: s
    for s in (
        StructureProfile(
            Structure.SINGLE_MESH,
            "Single mesh",
            "One watertight object. Simplest and most reliable for printing.",
            "experimental",
            "MVP target together with 3D printing.",
        ),
        StructureProfile(
            Structure.SEPARATE_PARTS,
            "Separate parts",
            "Several independent meshes, e.g. for multi-colour printing.",
            "planned",
            _PLANNED_STRUCTURE,
        ),
        StructureProfile(
            Structure.HYBRID_ASSEMBLY,
            "Hybrid assembly",
            "A main body with some separable parts.",
            "planned",
            _PLANNED_STRUCTURE,
        ),
        StructureProfile(
            Structure.ARTICULATED_ASSEMBLY,
            "Articulated assembly",
            "Parts with joints for posing or animation.",
            "planned",
            _PLANNED_STRUCTURE,
        ),
    )
}


def routable(availability: Availability) -> bool:
    return availability in ("verified", "experimental")
