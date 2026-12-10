"""Versioned contracts shared by the control plane and workers.

Only data shapes live here: no I/O, no business logic. Changing a model here changes
the published JSON Schema in ``packages/contracts/schemas``; ``scripts/export_schemas.py``
regenerates it and the drift test fails if the committed copy is stale.
"""

from image2mesh_contracts.adapter import (
    AdapterMetadata,
    CapabilityStatus,
    CommercialEligibility,
    InputMode,
)
from image2mesh_contracts.errors import ErrorBody, ErrorEnvelope
from image2mesh_contracts.health import ComponentHealth, HealthReport, HealthStatus
from image2mesh_contracts.worker import WorkerHeartbeat, WorkerKind

CONTRACTS_VERSION = "0.1.0"

__all__ = [
    "CONTRACTS_VERSION",
    "AdapterMetadata",
    "CapabilityStatus",
    "CommercialEligibility",
    "ComponentHealth",
    "ErrorBody",
    "ErrorEnvelope",
    "HealthReport",
    "HealthStatus",
    "InputMode",
    "WorkerHeartbeat",
    "WorkerKind",
]
