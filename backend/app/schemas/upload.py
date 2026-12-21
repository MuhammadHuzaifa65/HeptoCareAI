from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel


class ValidationStatus(str, Enum):
    valid = "Valid Medical File"
    unsupported = "Unsupported File Format"
    invalid = "Invalid or Corrupted File"
    not_recognized = "Medical Content Not Recognized"
    manual_review = "Manual Verification Required"


class AnalysisStatus(str, Enum):
    completed = "ANALYSIS_COMPLETED"
    inconclusive = "INCONCLUSIVE"
    not_analyzed = "NOT_ANALYZED"


class MedicalScanAnalysisResponse(BaseModel):
    execution_location: str = "local"
    analysis_id: Optional[str] = None
    analysis_status: str  # ANALYSIS_COMPLETED | INCONCLUSIVE | NOT_ANALYZED
    processing_status: str
    uploaded_filename: str
    imaging_modality: str
    scan_format: str
    detected_disease_task: str
    prediction_or_segmentation_result: Optional[str] = None
    model_name: Optional[str] = None
    model_version: Optional[str] = None
    model_source: Optional[str] = None
    published_validation: dict[str, Any] = {}
    confidence: Optional[float] = None
    warnings: list[str] = []
    explanation: str = ""
    findings: dict[str, Any] = {}
    visualization_base64: Optional[str] = None
    disclaimer: str
    created_at: Optional[str] = None


class ScanValidationResponse(BaseModel):
    valid: bool
    scan_format: str
    imaging_modality: str
    num_slices: int
    volume_shape: list[int] = []
    spacing_mm: list[float] = []
    orientation: str = "UNKNOWN"
    is_complete_3d: bool = False
    has_slice_gaps: bool = False
    mri_sequence_hint: Optional[str] = None
    warnings: list[str] = []
    errors: list[str] = []


class FileUploadResponse(BaseModel):
    file_id: Optional[str] = None
    analysis_id: Optional[str] = None
    file_name: str
    file_size: int
    file_type: str
    validation_status: ValidationStatus
    validation_message: str
    uploaded: bool
    analysis_status: str = "NOT_ANALYZED"
    file_prediction: Optional[str] = None
    file_confidence: Optional[float] = None
    findings_summary: Optional[str] = None
    extracted_alt: Optional[float] = None
    model_used: Optional[str] = None
    imaging_analysis: Optional[MedicalScanAnalysisResponse] = None


class FileRecord(BaseModel):
    id: str
    file_name: str
    file_size: int
    file_type: str
    validation_status: str
    created_at: str
    download_url: Optional[str] = None


class AnalysisJobResponse(BaseModel):
    reused: bool = False
    remaining_seconds: Optional[int] = None
    job_id: str
    status: str  # queued | running | completed | failed
    progress_pct: int = 0
    stage: str = "Queued"
    current_window: int = 0
    total_windows: int = 0
    validation_info: Optional[ScanValidationResponse] = None
    result: Optional[MedicalScanAnalysisResponse] = None
    error: Optional[str] = None
