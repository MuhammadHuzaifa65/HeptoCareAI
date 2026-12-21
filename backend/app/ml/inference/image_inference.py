"""
Unified Medical Image Inference Orchestrator for HepatoCare AI.

Coordinates:
- Multi-slice DICOM series and 3D NIfTI (.nii / .nii.gz) loading
- Modality-specific validation & preprocessing (CT HU vs MRI Z-score)
- Routing to independent disease/task-specific pretrained models
- Strict safety state enforcement (ANALYSIS_COMPLETED / INCONCLUSIVE / NOT_ANALYZED)
- Safe temporary handling and zero synthetic/random fallback
"""

from __future__ import annotations

import logging
from dataclasses import fields
from typing import Callable, Optional

from app.ml.inference.result_validator import (
    ACADEMIC_PROTOTYPE_DISCLAIMER,
    MedicalAnalysisOutput,
    validate_segmentation_result,
)
from app.ml.inference.window_progress import ProgressCallback
from app.ml.models.cirrhosis_model import run_cirrhosis_screening
from app.ml.models.fatty_liver_model import run_fatty_liver_screening
from app.ml.models.hepatocare_v8 import TASK_NAME as V8_TASK_NAME, TASK_V8, run_v8_analysis
# NOTE: the torch/MONAI based runners (ct_liver_model, tumor_model, mri_liver_model) are imported
# lazily inside the branches below. Importing them here made the web server take ~35 s to start.
from app.ml.preprocessing.ct_preprocessor import validate_ct_volume
from app.ml.preprocessing.dicom_processor import LoadedVolume, load_dicom_series
from app.ml.preprocessing.mri_preprocessor import validate_mri_volume
from app.ml.preprocessing.nifti_processor import load_nifti_volume

logger = logging.getLogger(__name__)

# Supported user-selectable analysis tasks
TASK_TUMOR = "liver_tumors"
TASK_CT_LIVER_SEG = "liver_segmentation"
TASK_MRI_LIVER_SEG = "mri_liver_segmentation"
TASK_FATTY_LIVER = "fatty_liver"
TASK_CIRRHOSIS = "cirrhosis"


def analyze_medical_volume(
    files: list[tuple[str, bytes]],
    requested_task: str = TASK_TUMOR,
    declared_modality: Optional[str] = None,
    liver_mask: tuple[str, bytes] | None = None,
    progress_callback: ProgressCallback = None,
    on_loaded: Optional[Callable[[LoadedVolume], None]] = None,
    allow_hosted_ct: bool = False,
) -> MedicalAnalysisOutput:
    """
    Run validated 3D medical scan preprocessing and pretrained model inference.
    """
    if requested_task == "auto" and liver_mask is not None:
        requested_task = TASK_V8
    if requested_task == TASK_V8:
        if (
            len(files) != 1
            or not files[0][0].lower().endswith((".nii", ".nii.gz"))
            or not liver_mask
            or not liver_mask[0].lower().endswith((".nii", ".nii.gz"))
            or (declared_modality and declared_modality.strip().upper() != "CT")
        ):
            return MedicalAnalysisOutput(
                analysis_status="NOT_ANALYZED",
                processing_status="unsupported",
                uploaded_filename=files[0][0] if files else "none",
                imaging_modality=declared_modality or "UNKNOWN",
                scan_format="UNKNOWN",
                detected_disease_task=V8_TASK_NAME,
                prediction_or_segmentation_result=None,
                model_name=None,
                model_version=None,
                model_source=None,
                explanation="V8 requires one 3D CT volume and its matching whole-liver mask in NIfTI format.",
            )

    if not files:
        return MedicalAnalysisOutput(
            analysis_status="NOT_ANALYZED",
            processing_status="unsupported",
            uploaded_filename="none",
            imaging_modality=declared_modality or "UNKNOWN",
            scan_format="UNKNOWN",
            detected_disease_task=requested_task,
            prediction_or_segmentation_result=None,
            model_name=None,
            model_version=None,
            model_source=None,
            warnings=["No scan files were uploaded."],
            explanation="Analysis not available for this scan.",
        )

    primary_name = files[0][0]
    lower_names = [fn.lower() for fn, _ in files]

    # Reject ordinary 2D screenshots / non-volumetric formats immediately (never run synthetic classifier)
    if all(n.endswith((".png", ".jpg", ".jpeg")) for n in lower_names):
        return MedicalAnalysisOutput(
            analysis_status="NOT_ANALYZED",
            processing_status="unsupported",
            uploaded_filename=primary_name,
            imaging_modality=declared_modality or "2D_IMAGE",
            scan_format="2D_IMAGE",
            detected_disease_task=requested_task,
            prediction_or_segmentation_result=None,
            model_name=None,
            model_version=None,
            model_source=None,
            warnings=[
                "2D PNG/JPEG images are not supported for diagnostic or volumetric liver analysis. "
                "The previous synthetic image model has been disabled."
            ],
            explanation=(
                "Analysis not available for this scan. Upload a complete 3D CT or MRI DICOM series "
                "or a 3D NIfTI (.nii / .nii.gz) volume."
            ),
        )

    # Load volume (NIfTI vs DICOM series)
    loaded: LoadedVolume
    if len(files) == 1 and (lower_names[0].endswith(".nii") or lower_names[0].endswith(".nii.gz")):
        loaded = load_nifti_volume(
            files[0][1],
            files[0][0],
            declared_modality=declared_modality,
            reject_nonfinite=requested_task == TASK_V8,
        )
        display_name = files[0][0]
    elif all(n.endswith((".dcm", ".dicom")) or "." not in n.split("/")[-1] for n in lower_names):
        loaded = load_dicom_series(files)
        display_name = (
            files[0][0] if len(files) == 1 else f"{files[0][0]} (+{len(files) - 1} slices)"
        )
    else:
        return MedicalAnalysisOutput(
            analysis_status="NOT_ANALYZED",
            processing_status="unsupported",
            uploaded_filename=primary_name,
            imaging_modality=declared_modality or "UNKNOWN",
            scan_format="MIXED_OR_UNSUPPORTED",
            detected_disease_task=requested_task,
            prediction_or_segmentation_result=None,
            model_name=None,
            model_version=None,
            model_source=None,
            warnings=["Mixed or unsupported scan file types provided."],
            explanation="Analysis not available for this scan. Upload either a DICOM series (.dcm) or a NIfTI volume (.nii / .nii.gz).",
        )

    if on_loaded:
        on_loaded(loaded)

    # Fatal decode/structure errors -> NOT_ANALYZED / failed
    if loaded.errors:
        return MedicalAnalysisOutput(
            analysis_status="NOT_ANALYZED",
            processing_status="failed",
            uploaded_filename=display_name,
            imaging_modality=loaded.modality,
            scan_format=loaded.source_format,
            detected_disease_task=requested_task,
            prediction_or_segmentation_result=None,
            model_name=None,
            model_version=None,
            model_source=None,
            warnings=loaded.errors + loaded.warnings,
            explanation="Analysis not available for this scan: " + "; ".join(loaded.errors),
        )

    # Incomplete 3D volume (e.g. single 2D slice or < 8 slices) -> INCONCLUSIVE
    if not loaded.is_complete_3d or loaded.has_slice_gaps:
        return MedicalAnalysisOutput(
            analysis_status="INCONCLUSIVE",
            processing_status="incomplete_scan",
            uploaded_filename=display_name,
            imaging_modality=loaded.modality,
            scan_format=loaded.source_format,
            detected_disease_task=requested_task,
            prediction_or_segmentation_result="Scan incomplete — complete 3D volume required",
            model_name=None,
            model_version=None,
            model_source=None,
            warnings=loaded.warnings,
            explanation=(
                "The scan has too few slices or irregular slice spacing. "
                "Please upload the complete axial DICOM series or 3D NIfTI volume."
            ),
            findings={"num_slices": loaded.num_slices, "volume_shape": list(loaded.volume.shape)},
        )

    # Check declared vs detected modality mismatch
    if declared_modality:
        decl_norm = "MR" if declared_modality.upper() in ("MR", "MRI") else declared_modality.upper()
        if loaded.modality != "UNKNOWN" and loaded.modality != decl_norm:
            return MedicalAnalysisOutput(
                analysis_status="NOT_ANALYZED",
                processing_status="unsupported",
                uploaded_filename=display_name,
                imaging_modality=loaded.modality,
                scan_format=loaded.source_format,
                detected_disease_task=requested_task,
                prediction_or_segmentation_result=None,
                model_name=None,
                model_version=None,
                model_source=None,
                warnings=[
                    f"Selected modality ({declared_modality}) does not match scan metadata ({loaded.modality})."
                ],
                explanation="Analysis not available for this scan due to modality mismatch.",
            )

    if requested_task == "auto":
        if loaded.modality == "CT":
            requested_task = TASK_TUMOR
        elif loaded.modality == "MR":
            requested_task = TASK_MRI_LIVER_SEG

    # Handle explicit unsupported disease tasks (Fatty Liver & Cirrhosis classification)
    if requested_task == TASK_FATTY_LIVER:
        res = run_fatty_liver_screening(loaded.modality)
        return MedicalAnalysisOutput(
            analysis_status="NOT_ANALYZED",
            processing_status="unsupported",
            uploaded_filename=display_name,
            imaging_modality=loaded.modality,
            scan_format=loaded.source_format,
            detected_disease_task=res["disease_task"],
            prediction_or_segmentation_result=None,
            model_name=res["model_name"],
            model_version=res["model_version"],
            model_source=res["model_source"],
            published_validation=res["published_validation"],
            warnings=res["warnings"] + loaded.warnings,
            explanation=res["explanation"],
        )

    if requested_task == TASK_CIRRHOSIS:
        res = run_cirrhosis_screening(loaded.modality)
        return MedicalAnalysisOutput(
            analysis_status="NOT_ANALYZED",
            processing_status="unsupported",
            uploaded_filename=display_name,
            imaging_modality=loaded.modality,
            scan_format=loaded.source_format,
            detected_disease_task=res["disease_task"],
            prediction_or_segmentation_result=None,
            model_name=res["model_name"],
            model_version=res["model_version"],
            model_source=res["model_source"],
            published_validation=res["published_validation"],
            warnings=res["warnings"] + loaded.warnings,
            explanation=res["explanation"],
        )

    # Modality routing: CT vs MRI vs unsupported (US/XA/NM/CR/etc.)
    if loaded.modality == "CT":
        ct_check = validate_ct_volume(loaded)
        if not ct_check.valid_hu:
            return MedicalAnalysisOutput(
                analysis_status="INCONCLUSIVE",
                processing_status="incomplete_scan",
                uploaded_filename=display_name,
                imaging_modality="CT",
                scan_format=loaded.source_format,
                detected_disease_task=requested_task,
                prediction_or_segmentation_result="Inconclusive — CT Hounsfield Units invalid",
                model_name=None,
                model_version=None,
                model_source=None,
                warnings=[ct_check.reason] + loaded.warnings,
                explanation=ct_check.reason,
                findings={"hu_min": ct_check.hu_min, "hu_max": ct_check.hu_max},
            )

        if requested_task == TASK_CT_LIVER_SEG:
            from app.ml.models.ct_liver_model import run_ct_liver_segmentation

            raw = run_ct_liver_segmentation(loaded, progress_callback=progress_callback)
        elif requested_task == TASK_V8 and liver_mask is not None:
            if progress_callback:
                progress_callback(0, 1, "Running HepatoCare V8 feature extraction...")
            return run_v8_analysis(loaded, display_name, liver_mask)
        elif requested_task == TASK_TUMOR:
            if allow_hosted_ct and loaded.source_format == "NIFTI":
                from app.ml.inference.remote_ct import gpu_endpoint_configured, try_gpu_ct

                if gpu_endpoint_configured():
                    if progress_callback:
                        progress_callback(0, 0, "Trying the hosted CT GPU...")
                    hosted = try_gpu_ct(files[0])
                    if hosted is not None:
                        hosted.uploaded_filename = display_name
                        hosted.execution_location = "hosted_gpu"
                        hosted.warnings = list(dict.fromkeys(loaded.warnings + hosted.warnings))
                        return MedicalAnalysisOutput(**{
                            field.name: getattr(hosted, field.name) for field in fields(MedicalAnalysisOutput)
                        })
                    if progress_callback:
                        progress_callback(0, 0, "Hosted CT unavailable. Starting local analysis...")
            from app.ml.models.tumor_model import run_ct_tumor_segmentation

            raw = run_ct_tumor_segmentation(loaded, progress_callback=progress_callback)
        else:
            return MedicalAnalysisOutput(
                analysis_status="NOT_ANALYZED",
                processing_status="unsupported",
                uploaded_filename=display_name,
                imaging_modality="CT",
                scan_format=loaded.source_format,
                detected_disease_task=requested_task,
                prediction_or_segmentation_result=None,
                model_name=None,
                model_version=None,
                model_source=None,
                warnings=[f"Task '{requested_task}' is not supported for CT scans."],
                explanation="Analysis not available for this scan.",
            )

    elif loaded.modality == "MR":
        mri_check = validate_mri_volume(loaded)
        if not mri_check.valid_mri:
            return MedicalAnalysisOutput(
                analysis_status="NOT_ANALYZED",
                processing_status="unsupported",
                uploaded_filename=display_name,
                imaging_modality="MR",
                scan_format=loaded.source_format,
                detected_disease_task=requested_task,
                prediction_or_segmentation_result=None,
                model_name=None,
                model_version=None,
                model_source=None,
                warnings=[mri_check.reason] + loaded.warnings,
                explanation="Analysis not available for this scan: " + mri_check.reason,
            )

        if requested_task in (TASK_MRI_LIVER_SEG, TASK_CT_LIVER_SEG):
            from app.ml.models.mri_liver_model import run_mri_liver_segmentation

            raw = run_mri_liver_segmentation(loaded, progress_callback=progress_callback)
        elif requested_task == TASK_TUMOR:
            return MedicalAnalysisOutput(
                analysis_status="NOT_ANALYZED",
                processing_status="unsupported",
                uploaded_filename=display_name,
                imaging_modality="MR",
                scan_format=loaded.source_format,
                detected_disease_task="Liver Tumors / Possible Liver Cancer (MRI)",
                prediction_or_segmentation_result=None,
                model_name="None (MRI Liver Tumor model unsupported)",
                model_version="unavailable",
                model_source="N/A",
                warnings=[
                    "No verified pretrained 3D MRI liver tumor segmentation or cancer classification "
                    "model is available. MRI support is currently limited to whole-liver anatomical segmentation."
                ] + loaded.warnings,
                explanation="Analysis not available for MRI liver tumor detection.",
            )
        else:
            return MedicalAnalysisOutput(
                analysis_status="NOT_ANALYZED",
                processing_status="unsupported",
                uploaded_filename=display_name,
                imaging_modality="MR",
                scan_format=loaded.source_format,
                detected_disease_task=requested_task,
                prediction_or_segmentation_result=None,
                model_name=None,
                model_version=None,
                model_source=None,
                warnings=[f"Task '{requested_task}' is not supported for MRI scans."],
                explanation="Analysis not available for this scan.",
            )
    else:
        return MedicalAnalysisOutput(
            analysis_status="NOT_ANALYZED",
            processing_status="unsupported",
            uploaded_filename=display_name,
            imaging_modality=loaded.modality,
            scan_format=loaded.source_format,
            detected_disease_task=requested_task,
            prediction_or_segmentation_result=None,
            model_name=None,
            model_version=None,
            model_source=None,
            warnings=[
                "Could not determine the NIfTI modality. Select CT or MRI and upload again."
                if loaded.source_format == "NIFTI" else
                f"Imaging modality '{loaded.modality}' is not supported. Supported modalities: CT and MRI."
            ] + loaded.warnings,
            explanation="Analysis not available for this scan.",
        )

    # Graceful handling when pretrained checkpoint weights are missing or failed checksum
    if raw.get("weights_missing"):
        return MedicalAnalysisOutput(
            analysis_status="NOT_ANALYZED",
            processing_status="weights_missing",
            uploaded_filename=display_name,
            imaging_modality=loaded.modality,
            scan_format=loaded.source_format,
            detected_disease_task=raw.get("disease_task", requested_task),
            prediction_or_segmentation_result=None,
            model_name=raw.get("model_name"),
            model_version=raw.get("model_version"),
            model_source=raw.get("model_source"),
            published_validation=raw.get("published_validation", {}),
            warnings=[raw.get("error") or "Pretrained model checkpoint weights are missing."] + loaded.warnings,
            explanation=(
                "Analysis not available for this scan because the pretrained model weights are not "
                "installed on the server. Run `python scripts/download_models.py` to download verified weights."
            ),
        )

    extra_findings_meta = {
        "num_slices": loaded.num_slices,
        "original_spacing_mm": [round(s, 3) for s in loaded.spacing_mm],
        "orientation": loaded.orientation_codes,
    }
    raw.setdefault("findings", {}).update(extra_findings_meta)

    return validate_segmentation_result(
        raw_result=raw,
        uploaded_filename=display_name,
        imaging_modality=loaded.modality,
        scan_format=loaded.source_format,
        has_slice_gaps=loaded.has_slice_gaps,
        extra_warnings=loaded.warnings,
    )
