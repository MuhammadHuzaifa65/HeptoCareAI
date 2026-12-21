"""
Liver Cirrhosis screening handler.

While CirrMRI600+ (MIC-DKFZ/nnUNet_cirrmri600) provides a validated T1/T2 MRI
whole-liver anatomical segmentation model (trained on cirrhotic and healthy
livers), it is a segmentation model rather than a cirrhosis classifier.
Cirrhosis disease classification therefore returns NOT_ANALYZED unless a
validated disease classifier becomes available.
"""

from __future__ import annotations

from app.ml.model_registry import get_model_entry


def run_cirrhosis_screening(modality: str) -> dict:
    entry = get_model_entry("cirrhosis_classifier")
    return {
        "analysis_status": "NOT_ANALYZED",
        "disease_task": "Liver Cirrhosis Classification",
        "modality": modality,
        "prediction": None,
        "confidence": None,
        "model_id": entry.model_id if entry else "cirrhosis_classifier",
        "model_name": entry.disease_name if entry else "Liver Cirrhosis Classification",
        "model_version": entry.version if entry else "unavailable",
        "model_source": entry.source_url if entry else "N/A",
        "published_validation": entry.published_metrics if entry else {},
        "warnings": [
            "Automated liver cirrhosis classification is not supported: no validated "
            "pretrained cirrhosis staging/classification checkpoint is available."
        ],
        "explanation": (
            "Analysis not available for automated Cirrhosis classification. For T1/T2 MRI scans, "
            "the validated CirrMRI600+ nnU-Net model can delineate whole-liver anatomy only."
        ),
    }
