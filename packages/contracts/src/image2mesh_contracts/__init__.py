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
from image2mesh_contracts.engines import (
    ENGINE_CATALOG,
    EngineDefaults,
    EngineSpec,
    catalog_by_id,
)
from image2mesh_contracts.errors import ErrorBody, ErrorEnvelope
from image2mesh_contracts.health import ComponentHealth, HealthReport, HealthStatus
from image2mesh_contracts.imaging import (
    Fingerprint,
    ImageAnalysis,
    ImageMetrics,
    ImageRejection,
    QAIssue,
    Severity,
    SubjectAnalysis,
    SubjectCategory,
)
from image2mesh_contracts.profiles import ANY_CATEGORY, Purpose, Structure
from image2mesh_contracts.worker import WorkerHeartbeat, WorkerKind

CONTRACTS_VERSION = "0.3.0"

__all__ = [
    "ANY_CATEGORY",
    "CONTRACTS_VERSION",
    "ENGINE_CATALOG",
    "AdapterMetadata",
    "CapabilityStatus",
    "CommercialEligibility",
    "ComponentHealth",
    "EngineDefaults",
    "EngineSpec",
    "ErrorBody",
    "ErrorEnvelope",
    "Fingerprint",
    "HealthReport",
    "HealthStatus",
    "ImageAnalysis",
    "ImageMetrics",
    "ImageRejection",
    "InputMode",
    "Purpose",
    "QAIssue",
    "Severity",
    "Structure",
    "SubjectAnalysis",
    "SubjectCategory",
    "WorkerHeartbeat",
    "WorkerKind",
    "catalog_by_id",
]
