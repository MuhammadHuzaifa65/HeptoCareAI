"""
Fatty Liver (Hepatic Steatosis) screening handler.

No verified open pretrained CT or MRI fatty liver disease classifier with
documented validation metrics and downloadable checkpoint is currently
available. In strict accordance with medical AI safety rules, this module
always returns NOT_ANALYZED rather than using synthetic heuristics.
"""

from __future__ import annotations

from app.ml.model_registry import get_model_entry


def run_fatty_liver_screening(modality: str) -> dict:
    entry = get_model_entry("fatty_liver_classifier")
    return {
        "analysis_status": "NOT_ANALYZED",
        "disease_task": "Fatty Liver (Hepatic Steatosis)",
        "modality": modality,
        "prediction": None,
        "confidence": None,
        "model_id": entry.model_id if entry else "fatty_liver_classifier",
        "model_name": entry.disease_name if entry else "Fatty Liver (Hepatic Steatosis)",
        "model_version": entry.version if entry else "unavailable",
        "model_source": entry.source_url if entry else "N/A",
        "published_validation": entry.published_metrics if entry else {},
        "warnings": [
            "Fatty liver (hepatic steatosis) disease classification is not available: "
            "no verified pretrained CT or MRI steatosis classifier with documented clinical "
            "validation metrics and weights is configured."
        ],
        "explanation": (
            "Analysis not available for Fatty Liver classification on this scan. "
            "Steatosis grading requires a validated proton-density fat fraction (MRI-PDFF) "
            "or multi-organ HU attenuation pipeline calibrated on clinical steatosis cohorts."
        ),
    }
