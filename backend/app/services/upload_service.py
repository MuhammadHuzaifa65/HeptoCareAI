"""
Upload and Medical Scan Analysis service for HepatoCare AI.
Coordinates 5-layer validation, 3D DICOM/NIfTI scan analysis,
user-scoped storage, and local SQLite / Supabase persistence.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
from threading import Lock
from typing import Callable, Optional

from app.core.db import (
    db_list_file_metadata,
    db_save_file_metadata,
    db_get_imaging_analysis,
    db_get_cached_analysis,
    db_list_imaging_analyses,
    db_save_imaging_analysis,
)
from app.core.supabase_client import get_supabase
from app.ml.file_classifier import _extract_alt_from_text, _extract_pdf_text
from app.ml.inference.image_inference import analyze_medical_volume
from app.ml.inference.window_progress import ProgressCallback
from app.ml.preprocessing.ct_preprocessor import validate_ct_volume
from app.ml.preprocessing.dicom_processor import LoadedVolume, load_dicom_series
from app.ml.preprocessing.mri_preprocessor import validate_mri_volume
from app.ml.preprocessing.nifti_processor import load_nifti_volume
from app.schemas.upload import (
    AnalysisJobResponse,
    FileUploadResponse,
    MedicalScanAnalysisResponse,
    ScanValidationResponse,
    ValidationStatus as SchemaValidationStatus,
)
from app.storage.file_storage import upload_file
from app.validators.file_validator import ValidationStatus, validate_medical_file

logger = logging.getLogger(__name__)

# Dedicated single-worker executor & thread-safe status map for non-blocking 3D scan inference
_ANALYSIS_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="scan-infer")
_ANALYSIS_JOBS: dict[str, dict] = {}
_ANALYSIS_JOBS_LOCK = Lock()


def validate_scan_files(
    files: list[tuple[str, bytes]],
    declared_modality: Optional[str] = None,
) -> ScanValidationResponse:
    """Validate a NIfTI volume or multi-slice DICOM series without running heavy inference."""
    if not files:
        return ScanValidationResponse(
            valid=False,
            scan_format="UNKNOWN",
            imaging_modality=declared_modality or "UNKNOWN",
            num_slices=0,
            errors=["No files provided."],
        )

    lower_names = [fn.lower() for fn, _ in files]
    if len(files) == 1 and (lower_names[0].endswith(".nii") or lower_names[0].endswith(".nii.gz")):
        loaded = load_nifti_volume(files[0][1], files[0][0], declared_modality=declared_modality)
    elif all(n.endswith((".dcm", ".dicom")) or "." not in n.split("/")[-1] for n in lower_names):
        loaded = load_dicom_series(files)
    else:
        return ScanValidationResponse(
            valid=False,
            scan_format="UNSUPPORTED",
            imaging_modality=declared_modality or "UNKNOWN",
            num_slices=len(files),
            errors=["Upload either a 3D DICOM series (.dcm) or a NIfTI volume (.nii / .nii.gz)."],
        )

    return _validation_info(loaded)


def _validation_info(loaded: LoadedVolume) -> ScanValidationResponse:
    warnings = list(loaded.warnings)
    errors = list(loaded.errors)

    if not errors and loaded.modality == "CT":
        ct_res = validate_ct_volume(loaded)
        if not ct_res.valid_hu:
            warnings.append(ct_res.reason)
    elif not errors and loaded.modality == "MR":
        mri_res = validate_mri_volume(loaded)
        if not mri_res.valid_mri:
            errors.append(mri_res.reason)

    valid = (len(errors) == 0) and loaded.is_complete_3d and loaded.modality in ("CT", "MR")
    return ScanValidationResponse(
        valid=valid,
        scan_format=loaded.source_format,
        imaging_modality=loaded.modality,
        num_slices=loaded.num_slices,
        volume_shape=list(loaded.volume.shape) if loaded.volume.size else [],
        spacing_mm=[round(float(x), 3) for x in loaded.spacing_mm],
        orientation=loaded.orientation_codes,
        is_complete_3d=loaded.is_complete_3d,
        has_slice_gaps=loaded.has_slice_gaps,
        mri_sequence_hint=loaded.mri_sequence_hint,
        warnings=warnings,
        errors=errors,
    )


def process_scan_analysis(
    files: list[tuple[str, bytes]],
    user_id: str,
    requested_task: str = "liver_tumors",
    declared_modality: Optional[str] = None,
    liver_mask: tuple[str, bytes] | None = None,
    progress_callback: ProgressCallback = None,
    on_loaded: Optional[Callable[[LoadedVolume], None]] = None,
    cache_key: str | None = None,
    allow_hosted_ct: bool = False,
) -> MedicalScanAnalysisResponse:
    """
    Validate and run pretrained 3D medical imaging analysis (never synthetic models).
    Persists result in user-scoped local SQLite storage and returns structured JSON.
    """
    output = analyze_medical_volume(
        files=files,
        requested_task=requested_task,
        declared_modality=declared_modality,
        liver_mask=liver_mask,
        progress_callback=progress_callback,
        on_loaded=on_loaded,
        allow_hosted_ct=allow_hosted_ct,
    )
    analysis_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    payload = asdict(output)
    payload["analysis_id"] = analysis_id
    payload["created_at"] = now

    db_save_imaging_analysis(analysis_id=analysis_id, user_id=user_id, payload=payload, fingerprint=cache_key)

    return MedicalScanAnalysisResponse(**payload)


def start_scan_analysis_job(
    files: list[tuple[str, bytes]],
    user_id: str,
    requested_task: str = "liver_tumors",
    declared_modality: Optional[str] = None,
    liver_mask: tuple[str, bytes] | None = None,
    allow_hosted_ct: bool = False,
) -> AnalysisJobResponse:
    """Enqueue a 3D scan analysis job in the background and return a job handle immediately."""
    # Reuse only the same account's exact inputs, including modality hints in filenames.
    # Bump this version when preprocessing, weights, or result rules change.
    key_parts = ["imaging-v1", requested_task, declared_modality, len(files)]
    if allow_hosted_ct:
        key_parts.append("allow-hosted-ct")
    digest = hashlib.sha256(json.dumps(key_parts).encode())
    for name, content in [*files, *([liver_mask] if liver_mask else [])]:
        digest.update(hashlib.sha256(name.encode()).digest())
        digest.update(hashlib.sha256(content).digest())
    fingerprint = digest.hexdigest()
    job_id = str(uuid.uuid4())
    with _ANALYSIS_JOBS_LOCK:
        for previous in _ANALYSIS_JOBS.values():
            if previous["user_id"] != user_id or previous["fingerprint"] != fingerprint:
                continue
            if previous["status"] in ("queued", "running"):
                return AnalysisJobResponse(**previous)
        # Evict oldest completed jobs if cache grows large
        if len(_ANALYSIS_JOBS) > 50:
            done_ids = [
                jid for jid, j in _ANALYSIS_JOBS.items()
                if j["status"] in ("completed", "failed")
            ]
            for jid in done_ids[:-20]:
                _ANALYSIS_JOBS.pop(jid, None)

        cached = db_get_cached_analysis(user_id, fingerprint)
        _ANALYSIS_JOBS[job_id] = {
            "fingerprint": fingerprint,
            "job_id": job_id,
            "user_id": user_id,
            "status": "completed" if cached else "queued",
            "progress_pct": 100 if cached else 5,
            "stage": "Loaded saved analysis" if cached else "Queued for 3D scan processing...",
            "current_window": 0,
            "total_windows": 0,
            "validation_info": None,
            "result": cached,
            "reused": bool(cached),
            "error": None,
        }
        if cached:
            return AnalysisJobResponse(**_ANALYSIS_JOBS[job_id])

    window_start = None

    def _on_progress(done: int, total: int, stage: str) -> None:
        nonlocal window_start
        if total > 1 and done == 0:
            window_start = time.monotonic()
        pct = 15 if total <= 0 else min(95, 15 + int((done / max(total, 1)) * 80))
        with _ANALYSIS_JOBS_LOCK:
            job = _ANALYSIS_JOBS.get(job_id)
            if job:
                job["status"] = "running"
                job["progress_pct"] = pct
                job["stage"] = stage
                job["current_window"] = done
                job["total_windows"] = total
                if window_start and 0 < done < total:
                    job["remaining_seconds"] = round((time.monotonic() - window_start) * (total - done) / done)
                else:
                    job["remaining_seconds"] = None

    def _on_loaded(loaded: LoadedVolume) -> None:
        info = _validation_info(loaded)
        with _ANALYSIS_JOBS_LOCK:
            _ANALYSIS_JOBS[job_id].update(validation_info=info, progress_pct=15,
                                         stage="Checking scan and selecting model...")

    def _worker() -> None:
        with _ANALYSIS_JOBS_LOCK:
            job = _ANALYSIS_JOBS.get(job_id)
            if job:
                job["status"] = "running"
                job["progress_pct"] = 10
                job["stage"] = "Validating 3D volume structure..."
        try:
            res = process_scan_analysis(
                files=files,
                user_id=user_id,
                requested_task=requested_task,
                declared_modality=declared_modality,
                liver_mask=liver_mask,
                progress_callback=_on_progress,
                on_loaded=_on_loaded,
                cache_key=fingerprint,
                allow_hosted_ct=allow_hosted_ct,
            )
            with _ANALYSIS_JOBS_LOCK:
                job = _ANALYSIS_JOBS.get(job_id)
                if job:
                    job["status"] = "completed"
                    job["progress_pct"] = 100
                    job["stage"] = "Analysis completed"
                    job["result"] = res
                    job["remaining_seconds"] = None
        except Exception as exc:
            logger.exception("Async scan analysis job %s failed", job_id)
            with _ANALYSIS_JOBS_LOCK:
                job = _ANALYSIS_JOBS.get(job_id)
                if job:
                    job["status"] = "failed"
                    job["progress_pct"] = 100
                    job["stage"] = "Analysis failed"
                    job["error"] = f"Scan analysis failed: {type(exc).__name__}"

    _ANALYSIS_EXECUTOR.submit(_worker)
    return get_scan_analysis_job(job_id, user_id)  # type: ignore[return-value]


def get_scan_analysis_job(job_id: str, user_id: str) -> Optional[AnalysisJobResponse]:
    """Return user-scoped background analysis job status."""
    with _ANALYSIS_JOBS_LOCK:
        job = _ANALYSIS_JOBS.get(job_id)
        if not job or job["user_id"] != user_id:
            return None
        return AnalysisJobResponse(
            job_id=job["job_id"],
            status=job["status"],
            progress_pct=job["progress_pct"],
            stage=job["stage"],
            current_window=job["current_window"],
            total_windows=job["total_windows"],
            remaining_seconds=job.get("remaining_seconds") if job["status"] == "running" else None,
            reused=job["reused"],
            validation_info=job["validation_info"],
            result=job["result"],
            error=job["error"],
        )


def get_analysis_by_id(analysis_id: str, user_id: str) -> Optional[dict]:
    return db_get_imaging_analysis(analysis_id=analysis_id, user_id=user_id)


def get_user_analyses(user_id: str, limit: int = 20) -> list[dict]:
    return db_list_imaging_analyses(user_id=user_id, limit=limit)


def process_upload(
    data: bytes,
    filename: str,
    content_type: str,
    user_id: str,
    requested_task: str = "liver_tumors",
    declared_modality: Optional[str] = None,
) -> FileUploadResponse:
    """
    Single-file upload pipeline (PDF lab reports, NIfTI volumes, DICOM, or rejected 2D images):
    1. Validate the file (5-layer)
    2. Record upload metadata locally or store the file in configured cloud storage
    3. For PDF: extract ALT biomarker only (never fake AI disease diagnosis)
       For NIfTI/DICOM: route to pretrained 3D medical imaging pipeline
       For PNG/JPG: explicitly mark NOT_ANALYZED (2D screenshots unsupported)
    """
    file_size = len(data)
    validation = validate_medical_file(data, filename)

    should_store = validation.status in (
        ValidationStatus.valid,
        ValidationStatus.manual_review,
    )

    file_id: Optional[str] = None
    uploaded = False

    if should_store:
        local = get_supabase() is None
        storage_path = None if local else upload_file(data, filename, content_type, user_id)
        if local or storage_path is not None:
            file_id = _save_file_record(
                user_id=user_id,
                filename=filename,
                file_size=file_size,
                file_type=validation.detected_type or content_type,
                validation_status=validation.status.value,
                storage_path=storage_path,
            )
            uploaded = file_id is not None

    schema_status_map = {
        ValidationStatus.valid: SchemaValidationStatus.valid,
        ValidationStatus.unsupported: SchemaValidationStatus.unsupported,
        ValidationStatus.invalid: SchemaValidationStatus.invalid,
        ValidationStatus.not_recognized: SchemaValidationStatus.not_recognized,
        ValidationStatus.manual_review: SchemaValidationStatus.manual_review,
    }

    extracted_alt: Optional[float] = None
    imaging_resp: Optional[MedicalScanAnalysisResponse] = None
    analysis_id: Optional[str] = None
    analysis_status = "NOT_ANALYZED"
    file_prediction: Optional[str] = None
    findings_summary: Optional[str] = None
    model_used: Optional[str] = None

    if should_store and validation.detected_type == "application/pdf":
        text = _extract_pdf_text(data)
        extracted_alt = _extract_alt_from_text(text)
        file_prediction = "PDF Lab/Report Validated (No AI Image Analysis)"
        findings_summary = (
            f"Verified PDF document. Extracted ALT: {extracted_alt} U/L."
            if extracted_alt is not None
            else "Verified PDF document. No numeric ALT value detected in text."
        )
        model_used = "Deterministic PDF Biomarker Parser"
    elif should_store and validation.detected_type in ("application/nifti", "application/dicom", "image/png", "image/jpeg"):
        imaging_resp = process_scan_analysis(
            files=[(filename, data)],
            user_id=user_id,
            requested_task=requested_task,
            declared_modality=declared_modality,
        )
        analysis_id = imaging_resp.analysis_id
        analysis_status = imaging_resp.analysis_status
        file_prediction = imaging_resp.prediction_or_segmentation_result or "Analysis not available for this scan."
        findings_summary = imaging_resp.explanation
        model_used = imaging_resp.model_name

    return FileUploadResponse(
        file_id=file_id,
        analysis_id=analysis_id,
        file_name=filename,
        file_size=file_size,
        file_type=validation.detected_type or content_type,
        validation_status=schema_status_map.get(validation.status, SchemaValidationStatus.invalid),
        validation_message=validation.message,
        uploaded=uploaded,
        analysis_status=analysis_status,
        file_prediction=file_prediction,
        file_confidence=None,
        findings_summary=findings_summary,
        extracted_alt=extracted_alt,
        model_used=model_used,
        imaging_analysis=imaging_resp,
    )


def _save_file_record(
    user_id: str,
    filename: str,
    file_size: int,
    file_type: str,
    validation_status: str,
    storage_path: Optional[str],
) -> Optional[str]:
    """Record an accepted upload. SQLite keeps only metadata."""
    supabase = get_supabase()

    record_id = str(uuid.uuid4())
    payload = {
        "id": record_id,
        "user_id": user_id,
        "file_name": filename,
        "file_size": file_size,
        "file_type": file_type,
        "storage_path": storage_path,
        "validation_status": validation_status,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    if supabase is None:
        db_save_file_metadata(payload)
        return record_id

    try:
        supabase.table("medical_files").insert(payload).execute()
        return record_id
    except Exception as e:
        logger.error("Failed to save medical_file record: %s", type(e).__name__)
        return None


def get_user_files(user_id: str) -> list[dict]:
    """Fetch all medical_files records for a user."""
    supabase = get_supabase()
    if supabase is None:
        return db_list_file_metadata(user_id)

    try:
        response = (
            supabase.table("medical_files")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .execute()
        )
        return response.data or []
    except Exception as e:
        logger.error("Failed to fetch medical files: %s", type(e).__name__)
        return db_list_file_metadata(user_id)
