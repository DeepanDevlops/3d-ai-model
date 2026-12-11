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
from image2mesh_contracts.jobs import (
    ArtifactName,
    CheckStatus,
    Claim,
    ClaimRequest,
    CompleteBody,
    FailBody,
    InputRef,
    JobDispatch,
    JobStatus,
    LeaseBody,
    LeaseState,
    PrintSettings,
    ProgressBody,
    ProvenanceBody,
    QualityCheck,
    QualityReport,
    WorkStage,
    queue_name,
)
from image2mesh_contracts.profiles import ANY_CATEGORY, Purpose, Structure
from image2mesh_contracts.worker import WorkerHeartbeat, WorkerKind

CONTRACTS_VERSION = "0.5.0"

__all__ = [
    "ANY_CATEGORY",
    "CONTRACTS_VERSION",
    "ENGINE_CATALOG",
    "AdapterMetadata",
    "ArtifactName",
    "CapabilityStatus",
    "CheckStatus",
    "Claim",
    "ClaimRequest",
    "CommercialEligibility",
    "CompleteBody",
    "ComponentHealth",
    "EngineDefaults",
    "EngineSpec",
    "ErrorBody",
    "ErrorEnvelope",
    "FailBody",
    "Fingerprint",
    "HealthReport",
    "HealthStatus",
    "ImageAnalysis",
    "ImageMetrics",
    "ImageRejection",
    "InputMode",
    "InputRef",
    "JobDispatch",
    "JobStatus",
    "LeaseBody",
    "LeaseState",
    "PrintSettings",
    "ProgressBody",
    "ProvenanceBody",
    "Purpose",
    "QAIssue",
    "QualityCheck",
    "QualityReport",
    "Severity",
    "Structure",
    "SubjectAnalysis",
    "SubjectCategory",
    "WorkStage",
    "WorkerHeartbeat",
    "WorkerKind",
    "catalog_by_id",
    "queue_name",
]
