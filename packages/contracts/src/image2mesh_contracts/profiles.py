"""Purpose and structure profiles (PB Phase 4, PRD §1.2, §3.1).

The user picks a purpose (what the asset is for) and a structure (how it is split into
parts). These are the router's primary requirements. Which of them the product can deliver
today is decided by the control plane (``routing.profiles``), not here.
"""

from __future__ import annotations

from enum import Enum


class Purpose(str, Enum):
    PRINT_3D = "3D_PRINT"
    GAMING_REALTIME = "GAMING_REALTIME"
    WEBSITE_GLTF = "WEBSITE_GLTF"
    ANIMATION_RIGGING = "ANIMATION_RIGGING"
    AR_VR = "AR_VR"
    GENERAL_EDITABLE = "GENERAL_EDITABLE"


class Structure(str, Enum):
    SINGLE_MESH = "SINGLE_MESH"
    SEPARATE_PARTS = "SEPARATE_PARTS"
    HYBRID_ASSEMBLY = "HYBRID_ASSEMBLY"
    ARTICULATED_ASSEMBLY = "ARTICULATED_ASSEMBLY"


# Category wildcard for engines that do not restrict the subject class. Until a classifier is
# approved (D-16, D-38) every subject is UNKNOWN, so only such engines can be routed to.
ANY_CATEGORY = "any"
