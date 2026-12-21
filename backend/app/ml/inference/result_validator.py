"""
Medical result safety validator for HepatoCare AI.

Enforces the three strict output states:
  - ANALYSIS_COMPLETED: Validated pretrained model successfully processed a supported 3D scan.
  - INCONCLUSIVE: Scan completeness, slice gaps, intensity anomalies, or anatomical plausibility
    prevent a reliable result.
  - NOT_ANALYZED: Unsupported format/modality/sequence/disease task or missing model weights.

Never fabricates confidence scores, never classifies unsupported images as Normal Liver,
and never interprets 0 segmented tumor voxels as proof of a healthy liver.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

ACADEMIC_PROTOTYPE_DISCLAIMER = (
    "This application is an academic screening-support prototype. "
    "Results are not a medical diagnosis and must be reviewed by a qualified healthcare professional."
)


@dataclass
class MedicalAnalysisOutput:
    analysis_status: str  # "ANALYSIS_COMPLETED" | "INCONCLUSIVE" | "NOT_ANALYZED"
    processing_status: str  # "completed" | "incomplete_scan" | "unsupported" | "weights_missing" | "failed"
    uploaded_filename: str
    imaging_modality: str
    scan_format: str
    detected_disease_task: str
    prediction_or_segmentation_result: Optional[str]
    model_name: Optional[str]
    model_version: Optional[str]
    model_source: Optional[str]
    published_validation: dict[str, Any] = field(default_factory=dict)
    confidence: Optional[float] = None  # Only populated when genuinely supported & documented
    warnings: list[str] = field(default_factory=list)
    explanation: str = ""
    execution_location: str = "local"
    findings: dict[str, Any] = field(default_factory=dict)
    visualization_base64: Optional[str] = None
    disclaimer: str = ACADEMIC_PROTOTYPE_DISCLAIMER


def validate_segmentation_result(
    raw_result: dict[str, Any],
    uploaded_filename: str,
    imaging_modality: str,
    scan_format: str,
    has_slice_gaps: bool,
    extra_warnings: list[str] | None = None,
) -> MedicalAnalysisOutput:
    """
    Apply clinical plausibility & safety checks to a raw 3D segmentation inference output.
    """
    warnings = list(extra_warnings or [])
    warnings.extend(raw_result.get("warnings", []))

    liver_vol_ml = raw_result.get("liver_volume_ml")
    task_type = raw_result.get("task_type", "anatomical_segmentation")

    # Plausibility check: adult human liver is typically ~800-2500 mL; < 150 mL or > 6000 mL suggests partial scan or unreliable mask
    if has_slice_gaps:
        return MedicalAnalysisOutput(
            analysis_status="INCONCLUSIVE",
            processing_status="incomplete_scan",
            uploaded_filename=uploaded_filename,
            imaging_modality=imaging_modality,
            scan_format=scan_format,
            detected_disease_task=raw_result["disease_task"],
            prediction_or_segmentation_result="Inconclusive due to incomplete/gapped 3D scan series",
            model_name=raw_result.get("model_name"),
            model_version=raw_result.get("model_version"),
            model_source=raw_result.get("model_source"),
            published_validation=raw_result.get("published_validation", {}),
            confidence=None,
            warnings=warnings,
            explanation=(
                "The uploaded 3D series has irregular slice spacing or missing slices, so volumetric "
                "segmentation measurements cannot be relied upon."
            ),
            findings=raw_result.get("findings", {}),
            visualization_base64=raw_result.get("visualization_base64"),
        )

    if liver_vol_ml is None or liver_vol_ml < 150.0 or liver_vol_ml > 6000.0:
        warnings.append(
            f"Segmented liver volume ({liver_vol_ml:.1f} mL) falls outside expected adult anatomical bounds "
            "(150–6000 mL); the scan may only partially cover the liver or depict another anatomical region."
            if liver_vol_ml is not None
            else "No coherent liver volume could be segmented from this scan."
        )
        return MedicalAnalysisOutput(
            analysis_status="INCONCLUSIVE",
            processing_status="incomplete_scan",
            uploaded_filename=uploaded_filename,
            imaging_modality=imaging_modality,
            scan_format=scan_format,
            detected_disease_task=raw_result["disease_task"],
            prediction_or_segmentation_result="Inconclusive — anatomical liver coverage insufficient",
            model_name=raw_result.get("model_name"),
            model_version=raw_result.get("model_version"),
            model_source=raw_result.get("model_source"),
            published_validation=raw_result.get("published_validation", {}),
            confidence=None,
            warnings=warnings,
            explanation=(
                "The pretrained segmentation model could not isolate a complete, anatomically plausible "
                "liver volume. Verify that the uploaded 3D volume covers the upper abdomen."
            ),
            findings=raw_result.get("findings", {}),
            visualization_base64=raw_result.get("visualization_base64"),
        )

    if task_type == "lesion_segmentation":
        warnings.append(
            "Tumor segmentation identifies suspected regions of interest only; it does not establish "
            "cancer diagnosis and absence of segmented lesions does not guarantee a healthy liver."
        )

    return MedicalAnalysisOutput(
        analysis_status="ANALYSIS_COMPLETED",
        processing_status="completed",
        uploaded_filename=uploaded_filename,
        imaging_modality=imaging_modality,
        scan_format=scan_format,
        detected_disease_task=raw_result["disease_task"],
        prediction_or_segmentation_result=raw_result.get("prediction"),
        model_name=raw_result.get("model_name"),
        model_version=raw_result.get("model_version"),
        model_source=raw_result.get("model_source"),
        published_validation=raw_result.get("published_validation", {}),
        # Segmentation Dice benchmarks are cohort metrics, not per-patient diagnostic accuracy
        confidence=None,
        warnings=warnings,
        explanation=raw_result.get("explanation", ""),
        findings=raw_result.get("findings", {}),
        visualization_base64=raw_result.get("visualization_base64"),
    )
