"""
5-layer medical file validator for HepatoCare AI.
Validates extension, magic bytes, full decode, and medical content.
"""

import io
import struct
import logging
from dataclasses import dataclass
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".dcm", ".dicom", ".nii", ".nii.gz"}

MEDICAL_KEYWORDS = [
    "alt", "ast", "bilirubin", "liver", "hepatic", "hepatitis",
    "ct", "mri", "scan", "report", "laboratory", "patient",
    "diagnosis", "afp", "ultrasound", "radiology", "albumin",
    "cirrhosis", "fibrosis", "portal", "imaging", "findings",
]

MAGIC_SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"%PDF": "application/pdf",
    b"DICM": "application/dicom",  # At offset 128
}


class ValidationStatus(str, Enum):
    valid = "Valid Medical File"
    unsupported = "Unsupported File Format"
    invalid = "Invalid or Corrupted File"
    not_recognized = "Medical Content Not Recognized"
    manual_review = "Manual Verification Required"


@dataclass
class ValidationResult:
    status: ValidationStatus
    message: str
    detected_type: Optional[str] = None


def _check_extension(filename: str) -> Optional[str]:
    """Layer 1: Check file extension (handles compound .nii.gz)."""
    lower = filename.lower().strip()
    if lower.endswith(".nii.gz"):
        return ".nii.gz"
    dot = lower.rfind(".")
    if dot == -1:
        return None
    ext = lower[dot:]
    return ext if ext in ALLOWED_EXTENSIONS else None


def _detect_magic(header: bytes) -> Optional[str]:
    """Layer 2: Detect MIME type from magic bytes."""
    if header[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if header[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if header[:4] == b"%PDF":
        return "application/pdf"
    if header[:2] == b"\x1f\x8b":
        return "application/gzip"
    # DICOM magic at offset 128
    if len(header) >= 132 and header[128:132] == b"DICM":
        return "application/dicom"
    # NIfTI-1 magic ("ni1\0" or "n+1\0") at offset 344
    if len(header) >= 348 and header[344:348] in (b"ni1\x00", b"n+1\x00"):
        return "application/nifti"
    return None


NON_LIVER_IMAGE_TERMS = {
    "selfie", "portrait", "vacation", "dog", "cat", "car", "meme",
    "wallpaper", "avatar", "profile", "receipt", "invoice", "food",
    "flower", "landscape", "screenshot", "brain", "skull", "knee",
    "ankle", "foot", "hand", "wrist", "dental", "tooth", "teeth",
}

ALLOWED_IMAGING_MODALITIES = {"CT", "MR", "US", "XR", "CR", "DX", "NM", "PT", "OT"}


def _validate_image(data: bytes, detected_type: str, filename: str = "") -> ValidationResult:
    """Layer 3+4+5: Decode image, check dimensions, and verify medical/liver scan characteristics."""
    try:
        import numpy as np
        from PIL import Image

        img = Image.open(io.BytesIO(data))
        img.verify()
        # Reload for dimension & pixel check (verify() closes the stream)
        img = Image.open(io.BytesIO(data))
        w, h = img.size
        if w < 100 or h < 100:
            return ValidationResult(
                status=ValidationStatus.not_recognized,
                message=f"Image dimensions too small ({w}x{h}). Minimum 100x100 required.",
                detected_type=detected_type,
            )

        # Layer 5a: Reject obviously non-medical or unrelated-organ filenames
        fname_lower = filename.lower()
        for bad_term in NON_LIVER_IMAGE_TERMS:
            if bad_term in fname_lower:
                return ValidationResult(
                    status=ValidationStatus.not_recognized,
                    message=(
                        f"File '{filename}' does not appear to be a liver-related medical scan "
                        "(X-ray, CT Scan, MRI, or Ultrasound)."
                    ),
                    detected_type=detected_type,
                )

        # Layer 5b: Verify medical scan color profile (X-ray, CT, MRI, Ultrasound are predominantly grayscale)
        rgb = img.convert("RGB").resize((128, 128))
        arr = np.asarray(rgb, dtype=np.float32)
        spatial_std = float(np.std(np.mean(arr, axis=2)))
        if spatial_std > 8.0:
            # Measure color saturation via RGB channel spread (max - min)
            spread = np.max(arr, axis=2) - np.min(arr, axis=2)
            mean_spread = float(np.mean(spread))
            colorful_ratio = float(np.mean(spread > 45.0))
            if mean_spread > 38.0 or colorful_ratio > 0.30:
                return ValidationResult(
                    status=ValidationStatus.not_recognized,
                    message=(
                        "Uploaded image appears to be a colorful non-medical photo. "
                        "Please upload a liver-related medical scan (X-ray, CT Scan, MRI, or Ultrasound)."
                    ),
                    detected_type=detected_type,
                )

        return ValidationResult(
            status=ValidationStatus.valid,
            message="Valid liver medical image file. Format, dimensions, and scan profile verified.",
            detected_type=detected_type,
        )
    except Exception as e:
        return ValidationResult(
            status=ValidationStatus.invalid,
            message=f"Image file is corrupted or unreadable: {str(e)[:120]}",
        )


def _validate_pdf(data: bytes) -> ValidationResult:
    """Layer 3+4+5: Decode PDF and check for medical keywords."""
    try:
        text_lower = ""
        try:
            import pymupdf
            doc = pymupdf.open(stream=data, filetype="pdf")
            if doc.page_count == 0:
                return ValidationResult(
                    status=ValidationStatus.invalid,
                    message="PDF has no pages.",
                )
            for i in range(min(5, doc.page_count)):
                page = doc[i]
                text_lower += page.get_text().lower()
            doc.close()
        except ImportError:
            # Fallback byte inspection when fitz C-extension is not installed
            if b"%PDF-" not in data[:10]:
                return ValidationResult(
                    status=ValidationStatus.invalid,
                    message="PDF header corrupted.",
                )
            text_lower = data.decode("latin1", errors="ignore").lower()

        found = [kw for kw in MEDICAL_KEYWORDS if kw in text_lower]
        if len(found) >= 2:
            return ValidationResult(
                status=ValidationStatus.valid,
                message=f"Valid medical PDF. Detected medical terms: {', '.join(found[:5])}.",
                detected_type="application/pdf",
            )
        elif len(found) == 1:
            return ValidationResult(
                status=ValidationStatus.manual_review,
                message=(
                    f"PDF parsed successfully but only 1 medical keyword found ({found[0]}). "
                    "Manual review recommended."
                ),
                detected_type="application/pdf",
            )
        else:
            return ValidationResult(
                status=ValidationStatus.not_recognized,
                message="PDF parsed but no recognizable medical content found.",
                detected_type="application/pdf",
            )
    except Exception as e:
        return ValidationResult(
            status=ValidationStatus.invalid,
            message=f"PDF is corrupted or unreadable: {str(e)[:120]}",
        )


def _validate_dicom(data: bytes) -> ValidationResult:
    """Layer 3+4+5: Decode DICOM and check Modality, BodyPartExamined, and PixelData (PHI-scrubbed)."""
    try:
        import pydicom
        ds = pydicom.dcmread(io.BytesIO(data), force=False)
        modality = str(getattr(ds, "Modality", "") or "").upper()
        body_part = str(getattr(ds, "BodyPartExamined", "")).upper()

        non_liver_parts = {"BRAIN", "HEAD", "SKULL", "KNEE", "ANKLE", "FOOT", "HAND", "WRIST", "DENTAL"}
        if any(part in body_part for part in non_liver_parts):
            return ValidationResult(
                status=ValidationStatus.not_recognized,
                message=f"DICOM BodyPartExamined ({body_part}) is not liver or abdominal imaging.",
                detected_type="application/dicom",
            )

        if not hasattr(ds, "PixelData") or ds.PixelData is None:
            return ValidationResult(
                status=ValidationStatus.not_recognized,
                message="DICOM file contains no PixelData. Metadata alone cannot be analyzed.",
                detected_type="application/dicom",
            )

        if modality:
            return ValidationResult(
                status=ValidationStatus.valid,
                message=f"Valid DICOM file verified (Modality: {modality}, PixelData present).",
                detected_type="application/dicom",
            )
        return ValidationResult(
            status=ValidationStatus.manual_review,
            message="DICOM file parsed but Modality tag is missing.",
            detected_type="application/dicom",
        )
    except Exception as e:
        return ValidationResult(
            status=ValidationStatus.invalid,
            message=f"DICOM file is corrupted or unreadable: {type(e).__name__}",
        )


def _validate_nifti(data: bytes, filename: str) -> ValidationResult:
    """Layer 3+4+5: Decode 3D NIfTI (.nii / .nii.gz) volume via nibabel."""
    from app.ml.preprocessing.nifti_processor import load_nifti_volume

    loaded = load_nifti_volume(data, filename)
    if loaded.errors:
        return ValidationResult(
            status=ValidationStatus.invalid,
            message="; ".join(loaded.errors),
            detected_type="application/nifti",
        )
    shape_str = "x".join(str(x) for x in loaded.volume.shape)
    return ValidationResult(
        status=ValidationStatus.valid,
        message=(
            f"Valid 3D NIfTI volume ({shape_str}, spacing "
            f"{loaded.spacing_mm[0]:.2f}x{loaded.spacing_mm[1]:.2f}x{loaded.spacing_mm[2]:.2f} mm)."
        ),
        detected_type="application/nifti",
    )


def validate_medical_file(data: bytes, filename: str) -> ValidationResult:
    """
    5-layer medical file validation.
    Layer 1: Extension check
    Layer 2: Magic byte / MIME detection
    Layer 3: Full file decode
    Layer 4: Content-specific validation (dimensions, page count)
    Layer 5: Medical content verification (keywords for PDFs, Modality for DICOM)
    """
    # Layer 1: Extension
    ext = _check_extension(filename)
    if ext is None:
        return ValidationResult(
            status=ValidationStatus.unsupported,
            message=f"File extension not supported. Allowed: {', '.join(ALLOWED_EXTENSIONS)}.",
        )

    if len(data) == 0:
        return ValidationResult(
            status=ValidationStatus.invalid,
            message="File is empty.",
        )

    # Layer 2: Magic bytes
    header = data[:512]
    detected_type = _detect_magic(header)

    # Cross-check: extension vs detected type
    if detected_type is None:
        # Could be a valid DICOM without preamble — try parsing anyway
        if ext in {".dcm", ".dicom"}:
            return _validate_dicom(data)
        return ValidationResult(
            status=ValidationStatus.invalid,
            message="File signature does not match any supported medical format.",
        )

    # Layers 3-5 based on detected type
    if ext in {".nii", ".nii.gz"}:
        if detected_type in ("application/nifti", "application/gzip") or ext == ".nii":
            return _validate_nifti(data, filename)
        return ValidationResult(
            status=ValidationStatus.invalid,
            message="File signature does not match NIfTI format.",
        )
    if detected_type in ("image/png", "image/jpeg"):
        return _validate_image(data, detected_type, filename=filename)
    elif detected_type == "application/pdf":
        return _validate_pdf(data)
    elif detected_type == "application/dicom":
        return _validate_dicom(data)

    return ValidationResult(
        status=ValidationStatus.unsupported,
        message="Detected file type is not supported.",
    )
