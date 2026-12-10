"""Subject segmentation / classification adapter interface (PB Phase 3 item 5, IN-06).

No model is installed in Phase 3, so the only implementation reports UNKNOWN explicitly.
A real classifier must implement ``SubjectAnalyzer`` and be added through the model
registry with its licence reviewed (Phase 4 and later); it must never be faked.
"""

from __future__ import annotations

from typing import Protocol

from PIL import Image

from image2mesh_contracts import SubjectAnalysis, SubjectCategory


class SubjectAnalyzer(Protocol):
    analyzer_id: str

    def analyze(self, image: Image.Image) -> SubjectAnalysis: ...


class NoSubjectAnalyzer:
    analyzer_id = "none"

    def analyze(self, image: Image.Image) -> SubjectAnalysis:
        del image
        return SubjectAnalysis(
            category=SubjectCategory.UNKNOWN,
            confidence=None,
            analyzer=self.analyzer_id,
            note="No subject classifier is installed; the subject type is not estimated.",
        )
