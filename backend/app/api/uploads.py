"""
Uploads & Medical Scan Analysis API router.

Endpoints:
  GET  /models                  — registered pretrained models, metrics, availability & unsupported tasks
  POST /validate                — validate DICOM series or NIfTI scan structure without inference
  POST /medical-file            — single-file upload (PDF reports, NIfTI, DICOM, rejected 2D images)
  POST /dicom-series            — multi-slice DICOM series upload & 3D pretrained inference
  POST /nifti                   — 3D NIfTI (.nii / .nii.gz) upload & pretrained inference
  POST /analyze                 — unified scan upload & analysis endpoint
  GET  /analysis/{analysis_id}  — user-scoped analysis result retrieval
  GET  /analyses                — list user's medical scan analyses
  GET  /                        — list user's uploaded medical files
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.core.config import settings
from app.ml.model_loader import get_imaging_models_summary
from app.ml.inference.remote_ct import gpu_endpoint_configured
from app.services.image_description import MAX_IMAGE_BYTES, ImageDescription, describe_image
from app.schemas.upload import (
    AnalysisJobResponse,
    FileUploadResponse,
    MedicalScanAnalysisResponse,
    ScanValidationResponse,
)
from app.services.upload_service import (
    get_analysis_by_id,
    get_scan_analysis_job,
    get_user_analyses,
    get_user_files,
    process_scan_analysis,
    process_upload,
    start_scan_analysis_job,
    validate_scan_files,
)

from app.api.access import get_current_user_id, require_subscription

logger = logging.getLogger(__name__)
router = APIRouter()

MAX_BYTES = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
MAX_SERIES_BYTES = max(MAX_BYTES, 200 * 1024 * 1024)  # DICOM series
MAX_NIFTI_BYTES = 300 * 1024 * 1024


def _upload_limit(files: list[UploadFile], default: int) -> int:
    if files and all((f.filename or "").lower().endswith((".nii", ".nii.gz")) for f in files):
        return MAX_NIFTI_BYTES
    return default


async def _read_checked_files(files: list[UploadFile], max_total_bytes: int) -> list[tuple[str, bytes]]:
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded.")
    max_total_bytes = _upload_limit(files, max_total_bytes)
    limit_mb = max_total_bytes // (1024 * 1024)
    # Starlette already knows multipart file sizes. Reject before copying to RAM.
    if sum(f.size or 0 for f in files) > max_total_bytes:
        raise HTTPException(413, f"Upload exceeds maximum allowed size ({limit_mb} MB).")
    collected: list[tuple[str, bytes]] = []
    total = 0
    for f in files:
        chunk = await f.read(max_total_bytes - total + 1)
        total += len(chunk)
        if total > max_total_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Upload exceeds maximum allowed size ({limit_mb} MB).",
            )
        collected.append((f.filename or "scan.bin", chunk))
    return collected


@router.get("/models")
async def get_model_availability(user_id: str = Depends(get_current_user_id)):
    """Return pretrained imaging model registry, checkpoint status, metrics, and limitations."""
    return {
        "models": get_imaging_models_summary(verify_checksums=False),
        "hosted_ct_enabled": gpu_endpoint_configured(),
        "image_description_enabled": bool(settings.GEMINI_API_KEY and settings.GEMINI_API_KEY.get_secret_value()),
        "supported_formats": [".dcm", ".dicom", ".nii", ".nii.gz", ".pdf (biomarker text only)"],
        "unsupported_formats": [".png", ".jpg", ".jpeg (2D screenshots not supported for volumetric diagnosis)"],
    }


@router.post("/describe-image", response_model=ImageDescription, dependencies=[Depends(require_subscription)])
async def upload_image_for_description(
    file: UploadFile = File(...),
    allow_gemini: bool = Form(default=False),
    user_id: str = Depends(get_current_user_id),
):
    """Accept one ordinary still image for an optional description."""
    data = await file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Choose an image no larger than 10 MB.")
    try:
        return await describe_image(data, allow_gemini=allow_gemini, user_id=user_id)
    except ValueError as exc:
        raise HTTPException(415, str(exc)) from exc


@router.post("/validate", response_model=ScanValidationResponse, dependencies=[Depends(require_subscription)])
async def validate_scan(
    files: list[UploadFile] = File(...),
    modality: Optional[str] = Form(default=None),
    user_id: str = Depends(get_current_user_id),
):
    """Validate DICOM series completeness/spacing or NIfTI volume structure."""
    loaded_files = await _read_checked_files(files, MAX_SERIES_BYTES)
    return validate_scan_files(loaded_files, declared_modality=modality)


@router.post("/medical-file", response_model=FileUploadResponse, dependencies=[Depends(require_subscription)])
async def upload_medical_file(
    file: UploadFile = File(...),
    requested_task: str = Form(default="auto"),
    modality: Optional[str] = Form(default=None),
    user_id: str = Depends(get_current_user_id),
):
    [(filename, data)] = await _read_checked_files([file], MAX_BYTES)

    return process_upload(
        data=data,
        filename=filename,
        content_type=file.content_type or "application/octet-stream",
        user_id=user_id,
        requested_task=requested_task,
        declared_modality=modality,
    )


@router.post("/dicom-series", response_model=MedicalScanAnalysisResponse, dependencies=[Depends(require_subscription)])
async def upload_dicom_series(
    files: list[UploadFile] = File(...),
    requested_task: str = Form(default="auto"),
    modality: Optional[str] = Form(default=None),
    user_id: str = Depends(get_current_user_id),
):
    """Upload a complete CT or MRI DICOM series and run pretrained 3D analysis."""
    loaded_files = await _read_checked_files(files, MAX_SERIES_BYTES)
    return await run_in_threadpool(
        process_scan_analysis,
        files=loaded_files,
        user_id=user_id,
        requested_task=requested_task,
        declared_modality=modality,
    )


@router.post("/nifti", response_model=MedicalScanAnalysisResponse, dependencies=[Depends(require_subscription)])
async def upload_nifti_volume(
    file: UploadFile = File(...),
    requested_task: str = Form(default="auto"),
    modality: Optional[str] = Form(default=None),
    user_id: str = Depends(get_current_user_id),
):
    """Upload a 3D NIfTI (.nii / .nii.gz) scan and run pretrained 3D analysis."""
    loaded_files = await _read_checked_files([file], MAX_SERIES_BYTES)
    return await run_in_threadpool(
        process_scan_analysis,
        files=loaded_files,
        user_id=user_id,
        requested_task=requested_task,
        declared_modality=modality,
    )


@router.post("/analyze", response_model=MedicalScanAnalysisResponse, dependencies=[Depends(require_subscription)])
async def analyze_medical_scan(
    files: list[UploadFile] = File(...),
    requested_task: str = Form(default="auto"),
    modality: Optional[str] = Form(default=None),
    liver_mask: Optional[UploadFile] = File(default=None),
    user_id: str = Depends(get_current_user_id),
):
    """Unified endpoint to analyze a DICOM series, NIfTI volume, or report unsupported scans safely."""
    uploads = [*files, liver_mask] if liver_mask is not None else files
    loaded_files = await _read_checked_files(uploads, MAX_SERIES_BYTES)
    loaded_mask = loaded_files.pop() if liver_mask is not None else None
    return await run_in_threadpool(
        process_scan_analysis,
        files=loaded_files,
        user_id=user_id,
        requested_task=requested_task,
        declared_modality=modality,
        liver_mask=loaded_mask,
    )


@router.post("/analyze-async", response_model=AnalysisJobResponse, dependencies=[Depends(require_subscription)])
async def analyze_medical_scan_async(
    files: list[UploadFile] = File(...),
    requested_task: str = Form(default="auto"),
    modality: Optional[str] = Form(default=None),
    liver_mask: Optional[UploadFile] = File(default=None),
    allow_hosted_ct: bool = Form(default=False),
    user_id: str = Depends(get_current_user_id),
):
    """Non-blocking scan analysis: returns a job_id immediately for live progress polling."""
    uploads = [*files, liver_mask] if liver_mask is not None else files
    loaded_files = await _read_checked_files(uploads, MAX_SERIES_BYTES)
    loaded_mask = loaded_files.pop() if liver_mask is not None else None
    return await run_in_threadpool(
        start_scan_analysis_job,
        files=loaded_files,
        user_id=user_id,
        requested_task=requested_task,
        declared_modality=modality,
        liver_mask=loaded_mask,
        allow_hosted_ct=allow_hosted_ct,
    )


@router.get("/jobs/{job_id}", response_model=AnalysisJobResponse)
async def get_analysis_job_status(
    job_id: str,
    user_id: str = Depends(get_current_user_id),
):
    """Poll progress and result of an async 3D scan analysis job (user-scoped)."""
    job = get_scan_analysis_job(job_id=job_id, user_id=user_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Analysis job not found")
    return job


@router.get("/analysis/{analysis_id}", response_model=MedicalScanAnalysisResponse)
async def get_medical_analysis(
    analysis_id: str,
    user_id: str = Depends(get_current_user_id),
):
    """Retrieve a user's stored medical imaging analysis result (user-scoped)."""
    record = get_analysis_by_id(analysis_id=analysis_id, user_id=user_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Medical imaging analysis record not found")
    return MedicalScanAnalysisResponse(**record)


@router.get("/analyses", response_model=list[MedicalScanAnalysisResponse])
async def list_medical_analyses(user_id: str = Depends(get_current_user_id)):
    """List the authenticated user's recent medical imaging analyses."""
    records = get_user_analyses(user_id=user_id)
    return [MedicalScanAnalysisResponse(**r) for r in records]


@router.get("/", response_model=list[dict])
async def list_files(user_id: str = Depends(get_current_user_id)):
    return get_user_files(user_id)
