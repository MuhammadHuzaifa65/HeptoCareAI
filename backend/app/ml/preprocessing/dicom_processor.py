"""
Safe, privacy-preserving 3D DICOM series loader for HepatoCare AI.

- Groups slices by StudyInstanceUID and SeriesInstanceUID.
- Sorts slices along slice normal using ImagePositionPatient (or InstanceNumber fallback).
- Applies RescaleSlope and RescaleIntercept per slice (critical for CT Hounsfield Units).
- Validates completeness, slice spacing consistency, uniform dimensions, and pixel data.
- Strips patient-identifying PHI metadata before returning any summary.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pydicom
from pydicom.errors import InvalidDicomError


@dataclass
class LoadedVolume:
    volume: np.ndarray  # 3D float32 array in (X, Y, Z) RAS-like or LPS array with affine
    affine: np.ndarray  # 4x4 voxel-to-world matrix
    spacing_mm: tuple[float, float, float]
    modality: str  # "CT" | "MR" | other DICOM Modality
    source_format: str  # "DICOM_SERIES" | "NIFTI"
    num_slices: int
    orientation_codes: str
    is_complete_3d: bool
    has_slice_gaps: bool = False
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    mri_sequence_hint: Optional[str] = None
    study_count: int = 1
    series_count: int = 1


def _compute_slice_normal(orientation: Optional[list[float]]) -> np.ndarray:
    if orientation and len(orientation) == 6:
        row_cos = np.array(orientation[:3], dtype=np.float64)
        col_cos = np.array(orientation[3:6], dtype=np.float64)
        normal = np.cross(row_cos, col_cos)
        norm = np.linalg.norm(normal)
        if norm > 1e-6:
            return normal / norm
    return np.array([0.0, 0.0, 1.0], dtype=np.float64)


def _infer_mri_sequence(ds: pydicom.Dataset) -> Optional[str]:
    parts = [
        str(getattr(ds, "SeriesDescription", "")),
        str(getattr(ds, "ProtocolName", "")),
        str(getattr(ds, "SequenceName", "")),
        str(getattr(ds, "ScanningSequence", "")),
    ]
    combined = " ".join(parts).upper()
    if any(k in combined for k in ("LOCALIZER", "SCOUT", "CALIBRATION")):
        return "LOCALIZER"
    if any(k in combined for k in ("DWI", "ADC", "DIFFUSION", "TRACE", "B1000", "B800")):
        return "DWI"
    if any(k in combined for k in ("MRCP", "CHOLANGIO", "SWI", "PERFUSION", "SPECTRO")):
        return "UNSUPPORTED_SPECIALIZED"
    if "T2" in combined or "SSFSE" in combined or "HASTE" in combined or "FSE" in combined:
        return "T2"
    if "T1" in combined or "VIBE" in combined or "LAVA" in combined or "THRIVE" in combined or "GRE" in combined:
        return "T1"
    # EchoTime/RepetitionTime heuristic if explicit labels absent
    try:
        te = float(getattr(ds, "EchoTime", 0) or 0)
        tr = float(getattr(ds, "RepetitionTime", 0) or 0)
        if te >= 60 and tr >= 1500:
            return "T2"
        if 0 < te <= 20 and 0 < tr <= 1000:
            return "T1"
    except (TypeError, ValueError):
        pass
    return "UNKNOWN"


def load_dicom_series(files_bytes: list[tuple[str, bytes]]) -> LoadedVolume:
    """
    Parse, validate, group, sort, and assemble a 3D DICOM series from uploaded slices.
    Never logs or exposes PHI metadata.
    """
    if not files_bytes:
        return LoadedVolume(
            volume=np.zeros((0, 0, 0), dtype=np.float32),
            affine=np.eye(4, dtype=np.float64),
            spacing_mm=(1.0, 1.0, 1.0),
            modality="UNKNOWN",
            source_format="DICOM_SERIES",
            num_slices=0,
            orientation_codes="UNKNOWN",
            is_complete_3d=False,
            errors=["No DICOM slice files were provided."],
        )

    datasets: list[tuple[str, pydicom.Dataset]] = []
    for fname, raw in files_bytes:
        try:
            ds = pydicom.dcmread(io.BytesIO(raw), force=False)
            datasets.append((fname, ds))
        except InvalidDicomError:
            return LoadedVolume(
                volume=np.zeros((0, 0, 0), dtype=np.float32),
                affine=np.eye(4, dtype=np.float64),
                spacing_mm=(1.0, 1.0, 1.0),
                modality="UNKNOWN",
                source_format="DICOM_SERIES",
                num_slices=0,
                orientation_codes="UNKNOWN",
                is_complete_3d=False,
                errors=[f"File '{fname}' is not a valid DICOM object or is corrupted."],
            )
        except Exception as exc:
            return LoadedVolume(
                volume=np.zeros((0, 0, 0), dtype=np.float32),
                affine=np.eye(4, dtype=np.float64),
                spacing_mm=(1.0, 1.0, 1.0),
                modality="UNKNOWN",
                source_format="DICOM_SERIES",
                num_slices=0,
                orientation_codes="UNKNOWN",
                is_complete_3d=False,
                errors=[f"Could not decode DICOM file '{fname}': {type(exc).__name__}"],
            )

    # Verify pixel data is present on every slice (never treat metadata alone as image evidence)
    for fname, ds in datasets:
        if not hasattr(ds, "PixelData") or ds.PixelData is None:
            return LoadedVolume(
                volume=np.zeros((0, 0, 0), dtype=np.float32),
                affine=np.eye(4, dtype=np.float64),
                spacing_mm=(1.0, 1.0, 1.0),
                modality=str(getattr(ds, "Modality", "UNKNOWN")).upper(),
                source_format="DICOM_SERIES",
                num_slices=len(datasets),
                orientation_codes="UNKNOWN",
                is_complete_3d=False,
                errors=[f"DICOM slice '{fname}' contains no PixelData. Metadata alone cannot be analyzed."],
            )

    study_uids = {str(getattr(ds, "StudyInstanceUID", "")) for _, ds in datasets}
    series_uids = {str(getattr(ds, "SeriesInstanceUID", "")) for _, ds in datasets}
    modalities = {str(getattr(ds, "Modality", "UNKNOWN")).upper() for _, ds in datasets}

    if len(modalities) > 1:
        return LoadedVolume(
            volume=np.zeros((0, 0, 0), dtype=np.float32),
            affine=np.eye(4, dtype=np.float64),
            spacing_mm=(1.0, 1.0, 1.0),
            modality="MIXED",
            source_format="DICOM_SERIES",
            num_slices=len(datasets),
            orientation_codes="UNKNOWN",
            is_complete_3d=False,
            study_count=len(study_uids),
            series_count=len(series_uids),
            errors=["Uploaded DICOM files mix multiple imaging modalities. Please upload one series at a time."],
        )

    if len(study_uids) > 1 or len(series_uids) > 1:
        return LoadedVolume(
            volume=np.zeros((0, 0, 0), dtype=np.float32),
            affine=np.eye(4, dtype=np.float64),
            spacing_mm=(1.0, 1.0, 1.0),
            modality=next(iter(modalities)),
            source_format="DICOM_SERIES",
            num_slices=len(datasets),
            orientation_codes="UNKNOWN",
            is_complete_3d=False,
            study_count=len(study_uids),
            series_count=len(series_uids),
            errors=[
                f"Uploaded files span {len(study_uids)} study/studies and {len(series_uids)} series. "
                "Upload slices belonging to a single StudyInstanceUID and SeriesInstanceUID."
            ],
        )

    modality = next(iter(modalities))
    ref_ds = datasets[0][1]

    # Validate uniform 2D slice dimensions
    shapes = {(int(getattr(ds, "Rows", 0)), int(getattr(ds, "Columns", 0))) for _, ds in datasets}
    if len(shapes) != 1 or (0, 0) in shapes:
        return LoadedVolume(
            volume=np.zeros((0, 0, 0), dtype=np.float32),
            affine=np.eye(4, dtype=np.float64),
            spacing_mm=(1.0, 1.0, 1.0),
            modality=modality,
            source_format="DICOM_SERIES",
            num_slices=len(datasets),
            orientation_codes="UNKNOWN",
            is_complete_3d=False,
            errors=["DICOM slices have inconsistent or missing Rows/Columns dimensions."],
        )

    # Sort slices by projection of ImagePositionPatient onto slice normal, else InstanceNumber
    orientation_attr = getattr(ref_ds, "ImageOrientationPatient", None)
    orientation = [float(x) for x in orientation_attr] if orientation_attr is not None else None
    slice_normal = _compute_slice_normal(orientation)

    def _slice_sort_key(item: tuple[str, pydicom.Dataset]) -> tuple[int, float, int]:
        _, ds = item
        ipp = getattr(ds, "ImagePositionPatient", None)
        inst = int(getattr(ds, "InstanceNumber", 0) or 0)
        if ipp is not None and len(ipp) == 3:
            pos = np.array([float(ipp[0]), float(ipp[1]), float(ipp[2])], dtype=np.float64)
            return (0, float(np.dot(pos, slice_normal)), inst)
        sloc = getattr(ds, "SliceLocation", None)
        if sloc is not None:
            return (1, float(sloc), inst)
        return (2, float(inst), inst)

    datasets.sort(key=_slice_sort_key)

    # Assemble 3D volume (Rows, Columns, NumSlices) -> transpose to (Columns/X, Rows/Y, Z) for nibabel/MONAI RAS convention
    warnings: list[str] = []
    slice_arrays: list[np.ndarray] = []
    positions: list[float] = []

    for fname, ds in datasets:
        try:
            px = ds.pixel_array
            if px.ndim == 3:
                # Multi-frame single DICOM object (e.g. Enhanced CT/MR)
                if len(datasets) == 1 and px.shape[0] >= 8:
                    slope = float(getattr(ds, "RescaleSlope", 1.0) or 1.0)
                    intercept = float(getattr(ds, "RescaleIntercept", 0.0) or 0.0)
                    vol_mf = (px.astype(np.float32) * slope + intercept).transpose(2, 1, 0)
                    ps = getattr(ds, "PixelSpacing", [1.0, 1.0])
                    st = float(getattr(ds, "SliceThickness", 1.5) or 1.5)
                    affine = np.diag([-float(ps[1]), -float(ps[0]), st, 1.0])
                    return LoadedVolume(
                        volume=vol_mf,
                        affine=affine,
                        spacing_mm=(float(ps[1]), float(ps[0]), st),
                        modality=modality,
                        source_format="DICOM_SERIES",
                        num_slices=int(px.shape[0]),
                        orientation_codes="LPS->RAS",
                        is_complete_3d=True,
                        warnings=warnings,
                        mri_sequence_hint=_infer_mri_sequence(ds) if modality == "MR" else None,
                    )
                return LoadedVolume(
                    volume=np.zeros((0, 0, 0), dtype=np.float32),
                    affine=np.eye(4, dtype=np.float64),
                    spacing_mm=(1.0, 1.0, 1.0),
                    modality=modality,
                    source_format="DICOM_SERIES",
                    num_slices=len(datasets),
                    orientation_codes="UNKNOWN",
                    is_complete_3d=False,
                    errors=[f"DICOM slice '{fname}' is multi-channel/RGB and unsupported for CT/MRI inference."],
                )
            slope = float(getattr(ds, "RescaleSlope", 1.0) or 1.0)
            intercept = float(getattr(ds, "RescaleIntercept", 0.0) or 0.0)
            rescaled = px.astype(np.float32) * slope + intercept
            slice_arrays.append(rescaled)
            ipp = getattr(ds, "ImagePositionPatient", None)
            if ipp is not None and len(ipp) == 3:
                positions.append(float(np.dot(np.array(ipp, dtype=np.float64), slice_normal)))
        except Exception as exc:
            return LoadedVolume(
                volume=np.zeros((0, 0, 0), dtype=np.float32),
                affine=np.eye(4, dtype=np.float64),
                spacing_mm=(1.0, 1.0, 1.0),
                modality=modality,
                source_format="DICOM_SERIES",
                num_slices=len(datasets),
                orientation_codes="UNKNOWN",
                is_complete_3d=False,
                errors=[f"Failed to decode pixel matrix from '{fname}': {type(exc).__name__}"],
            )

    # Pixel spacing & slice spacing calculation
    ps_attr = getattr(ref_ds, "PixelSpacing", [1.0, 1.0])
    row_spacing = float(ps_attr[0]) if len(ps_attr) >= 1 else 1.0
    col_spacing = float(ps_attr[1]) if len(ps_attr) >= 2 else 1.0

    has_gaps = False
    if len(positions) >= 2:
        diffs = np.abs(np.diff(positions))
        positive_diffs = diffs[diffs > 1e-4]
        if len(positive_diffs) == 0:
            has_gaps = True
            warnings.append("Duplicate ImagePositionPatient values detected across slices.")
            slice_spacing = float(getattr(ref_ds, "SliceThickness", 1.5) or 1.5)
        else:
            slice_spacing = float(np.median(positive_diffs))
            if float(np.max(positive_diffs)) > max(slice_spacing * 2.2, slice_spacing + 2.0):
                has_gaps = True
                warnings.append(
                    f"Irregular slice spacing detected (median {slice_spacing:.2f} mm, "
                    f"max gap {float(np.max(positive_diffs)):.2f} mm). Series may be incomplete."
                )
    else:
        slice_spacing = float(
            getattr(ref_ds, "SpacingBetweenSlices", None)
            or getattr(ref_ds, "SliceThickness", None)
            or 1.5
        )
        if len(datasets) > 1:
            warnings.append("ImagePositionPatient missing; slice order inferred from metadata.")

    num_slices = len(slice_arrays)
    is_complete_3d = num_slices >= 8
    if num_slices == 1:
        warnings.append(
            "Single 2D DICOM slice uploaded. A complete multi-slice 3D DICOM series is required "
            "for validated volumetric CT/MRI screening support."
        )
    elif num_slices < 8:
        warnings.append(
            f"Incomplete 3D DICOM series ({num_slices} slices). Minimum 8 axial slices required for volumetric analysis."
        )

    # Stack (Rows, Cols, Z) -> transpose to (Cols, Rows, Z) and convert DICOM LPS to NIfTI RAS via negative X, Y axes
    vol_3d = np.stack(slice_arrays, axis=-1).transpose(1, 0, 2).astype(np.float32)
    # LPS -> RAS flip on X and Y so Orientationd(axcodes="RAS") aligns accurately
    vol_ras = vol_3d[::-1, ::-1, :].copy()
    affine = np.diag([col_spacing, row_spacing, slice_spacing, 1.0]).astype(np.float64)

    mri_seq = _infer_mri_sequence(ref_ds) if modality == "MR" else None

    return LoadedVolume(
        volume=vol_ras,
        affine=affine,
        spacing_mm=(col_spacing, row_spacing, slice_spacing),
        modality=modality,
        source_format="DICOM_SERIES",
        num_slices=num_slices,
        orientation_codes="RAS",
        is_complete_3d=is_complete_3d,
        has_slice_gaps=has_gaps,
        warnings=warnings,
        mri_sequence_hint=mri_seq,
    )
