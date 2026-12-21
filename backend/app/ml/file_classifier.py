"""
Medical Document / File Classifier Compatibility Wrapper for HepatoCare AI.

CRITICAL SAFETY CHANGE:
- The previous synthetic image classifier (trained on generated ellipses/noise)
  and synthetic 12-sentence report classifier are PERMANENTLY DISABLED.
- Never runs synthetic RF/MLP models on medical images (PNG, JPG, DICOM, NIfTI).
- For PDF laboratory/radiology reports: extracts verifiable numeric ALT (U/L)
  biomarker text when explicitly present, and marks automated disease diagnosis
  as NOT_ANALYZED (requiring physician review).
- For 3D medical imaging (DICOM series / NIfTI), delegates to
  app.ml.inference.image_inference.analyze_medical_volume().
"""

from __future__ import annotations

import logging
import re
import zlib
from dataclasses import dataclass
from typing import Optional

from app.ml.inference.image_inference import analyze_medical_volume

logger = logging.getLogger(__name__)


@dataclass
class FileAnalysisResult:
    prediction: str  # "ANALYSIS_COMPLETED", "INCONCLUSIVE", or "NOT_ANALYZED"
    confidence: Optional[float]  # Always None unless genuinely supported
    findings_summary: str
    extracted_alt: Optional[float] = None
    model_used: str = "Disabled (Synthetic Classifier Removed)"
    analysis_status: str = "NOT_ANALYZED"


def load_file_models() -> bool:
    """Synthetic file models are intentionally disabled; return False."""
    return False


def _extract_pdf_text(data: bytes) -> str:
    """Extract readable text from PDF bytes using PyMuPDF (with stream fallback)."""
    try:
        import pymupdf

        doc = pymupdf.open(stream=data, filetype="pdf")
        text = " ".join(doc[i].get_text() for i in range(min(5, doc.page_count)))
        doc.close()
        if text.strip():
            return text
    except Exception:
        pass

    chunks = [data.decode("latin1", errors="ignore")]
    for match in re.finditer(rb"stream[\r\n]+(.*?)[\r\n]+endstream", data, re.DOTALL):
        try:
            decompressed = zlib.decompress(match.group(1))
            chunks.append(decompressed.decode("latin1", errors="ignore"))
        except Exception:
            pass
    combined = " ".join(chunks)
    return re.sub(r"[^\w\s./:-]", " ", combined)


def _extract_alt_from_text(text: str) -> Optional[float]:
    """Extract numeric ALT value if explicitly present in lab report text."""
    patterns = [
        r"\bALT\b[^\d]{0,20}(\d{1,5}(?:\.\d+)?)",
        r"Alanine\s+Aminotransferase[^\d]{0,25}(\d{1,5}(?:\.\d+)?)",
        r"\bSGPT\b[^\d]{0,20}(\d{1,5}(?:\.\d+)?)",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            try:
                val = float(m.group(1))
                if 1.0 <= val <= 10000.0:
                    return val
            except ValueError:
                continue
    return None


def analyze_medical_file(
    data: bytes,
    detected_type: str,
    filename: str = "scan",
    requested_task: str = "liver_tumors",
    declared_modality: Optional[str] = None,
) -> FileAnalysisResult:
    """
    Safe non-synthetic medical file analysis:
    - PDF: extracts explicit ALT value if present; does NOT output unvalidated AI disease predictions.
    - PNG/JPEG: returns NOT_ANALYZED (ordinary 2D images are unsupported for volumetric CT/MRI screening).
    - NIfTI / DICOM: routes through the pretrained 3D medical imaging pipeline.
    """
    if detected_type == "application/pdf":
        text = _extract_pdf_text(data)
        extracted_alt = _extract_alt_from_text(text)
        alt_note = (
            f" Extracted ALT biomarker: {extracted_alt} U/L."
            if extracted_alt is not None
            else " No numeric ALT value found in document text."
        )
        return FileAnalysisResult(
            prediction="Analysis not available for PDF documents (text biomarker extraction only)",
            confidence=None,
            findings_summary=(
                "PDF document validated. Automated AI disease diagnosis is not performed on PDF reports;"
                + alt_note
            ),
            extracted_alt=extracted_alt,
            model_used="Deterministic PDF Biomarker Parser (No AI Diagnosis)",
            analysis_status="NOT_ANALYZED",
        )

    if detected_type in ("application/dicom", "application/nifti", "image/png", "image/jpeg"):
        res = analyze_medical_volume(
            files=[(filename, data)],
            requested_task=requested_task,
            declared_modality=declared_modality,
        )
        return FileAnalysisResult(
            prediction=res.prediction_or_segmentation_result or "Analysis not available for this scan.",
            confidence=res.confidence,
            findings_summary=res.explanation,
            extracted_alt=None,
            model_used=res.model_name or "Pretrained 3D Medical Imaging Pipeline",
            analysis_status=res.analysis_status,
        )

    return FileAnalysisResult(
        prediction="Analysis not available for this scan.",
        confidence=None,
        findings_summary="Unsupported file type for medical imaging analysis.",
        extracted_alt=None,
        model_used="None",
        analysis_status="NOT_ANALYZED",
    )
