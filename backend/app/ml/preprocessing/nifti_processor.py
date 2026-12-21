"""
3D NIfTI (.nii / .nii.gz) loader for HepatoCare AI.

Reads complete 3D medical volumes with nibabel inside an isolated temporary
directory, preserving voxel spacing and affine orientation (canonicalized to RAS).
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Optional

import nibabel as nib
import numpy as np

from app.ml.preprocessing.dicom_processor import LoadedVolume


def load_nifti_volume(
    data: bytes,
    filename: str,
    declared_modality: Optional[str] = None,
    *,
    reject_nonfinite: bool = False,
) -> LoadedVolume:
    """
    Decode and validate a .nii or .nii.gz 3D volume from raw bytes.
    """
    suffix = ".nii.gz" if filename.lower().endswith(".nii.gz") else ".nii"
    warnings: list[str] = []

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir) / f"scan{suffix}"
            tmp_path.write_bytes(data)

            img = nib.load(str(tmp_path), mmap=False)
            orig_axcodes = "".join(nib.aff2axcodes(img.affine))
            canonical = nib.as_closest_canonical(img)
            arr = canonical.get_fdata(dtype=np.float32)
            affine = np.asarray(canonical.affine, dtype=np.float64)
            zooms = canonical.header.get_zooms()
    except Exception as exc:
        return LoadedVolume(
            volume=np.zeros((0, 0, 0), dtype=np.float32),
            affine=np.eye(4, dtype=np.float64),
            spacing_mm=(1.0, 1.0, 1.0),
            modality=(declared_modality or "UNKNOWN").upper(),
            source_format="NIFTI",
            num_slices=0,
            orientation_codes="UNKNOWN",
            is_complete_3d=False,
            errors=[f"Failed to decode NIfTI volume '{filename}': {type(exc).__name__}"],
        )

    # Validate 3D dimensionality
    if arr.ndim == 4 and arr.shape[3] == 1:
        arr = arr[:, :, :, 0]
    elif arr.ndim != 3:
        return LoadedVolume(
            volume=np.zeros((0, 0, 0), dtype=np.float32),
            affine=affine,
            spacing_mm=(1.0, 1.0, 1.0),
            modality=(declared_modality or "UNKNOWN").upper(),
            source_format="NIFTI",
            num_slices=0,
            orientation_codes=orig_axcodes,
            is_complete_3d=False,
            errors=[
                f"Expected a 3D NIfTI volume, got {arr.ndim}D shape {tuple(arr.shape)}."
            ],
        )

    errors: list[str] = []
    if not np.all(np.isfinite(arr)):
        if reject_nonfinite:
            errors.append("The CT volume contains non-finite voxel values.")
        else:
            warnings.append("Non-finite voxel values (NaN/Inf) replaced with 0.")
            arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)

    sx, sy, sz = (float(zooms[0]), float(zooms[1]), float(zooms[2])) if len(zooms) >= 3 else (1.0, 1.0, 1.0)
    if any(z <= 0.05 or z > 20.0 for z in (sx, sy, sz)):
        warnings.append(f"Unusual NIfTI voxel spacing detected: ({sx:.2f}, {sy:.2f}, {sz:.2f}) mm.")

    nx, ny, nz = arr.shape
    is_complete_3d = min(nx, ny) >= 32 and nz >= 8
    if not is_complete_3d:
        warnings.append(
            f"NIfTI volume shape {tuple(arr.shape)} is too small or incomplete for 3D volumetric inference "
            "(requires >= 32x32 in-plane and >= 8 slices)."
        )

    modality = _infer_nifti_modality(arr, filename, declared_modality, finite=not errors)
    if not declared_modality and modality != "UNKNOWN":
        warnings.append(f"NIfTI modality inferred as {modality}. Confirm the modality before using this result.")

    # Infer MRI sequence hint from filename if MRI
    seq_hint = None
    if modality == "MR":
        fn = filename.lower()
        if any(k in fn for k in ("dwi", "adc", "diffusion")):
            seq_hint = "DWI"
        elif any(k in fn for k in ("localizer", "scout")):
            seq_hint = "LOCALIZER"
        elif "t2" in fn:
            seq_hint = "T2"
        elif "t1" in fn:
            seq_hint = "T1"
        else:
            seq_hint = "UNKNOWN"

    return LoadedVolume(
        volume=arr.astype(np.float32, copy=False),
        affine=affine,
        spacing_mm=(sx, sy, sz),
        modality=modality,
        source_format="NIFTI",
        num_slices=int(nz),
        orientation_codes=f"{orig_axcodes}->RAS",
        is_complete_3d=is_complete_3d,
        warnings=warnings,
        errors=errors,
        mri_sequence_hint=seq_hint,
    )


def _infer_nifti_modality(
    arr: np.ndarray, filename: str, declared: Optional[str], *, finite: bool = True
) -> str:
    if declared and declared.strip():
        d = declared.strip().upper()
        if d in ("MRI", "MR"):
            return "MR"
        if d == "CT":
            return "CT"
    # Avoid interpreting identifiers such as patient123 or ct1 as an MRI sequence.
    tokens = set(re.split(r"[^a-z0-9]+", filename.lower()))
    mr_hint = bool(tokens & {"mr", "mri", "t1", "t2", "t1w", "t2w", "dwi", "adc"})
    # Compare against the two ranks used by NumPy's interpolated fifth percentile.
    # Usually both ranks are on the same side of the threshold, so no partition is needed.
    if finite and arr.size:
        rank = (arr.size - 1) * 0.05
        count = np.count_nonzero(arr <= -150.0)
        if count > np.ceil(rank):
            ct_range = True
        elif count <= np.floor(rank):
            ct_range = False
        else:
            ct_range = float(np.percentile(arr, 5)) <= -150.0
    else:
        ct_range = bool(arr.size and float(np.percentile(arr, 5)) <= -150.0)
    if mr_hint:
        return "UNKNOWN" if ct_range or "ct" in tokens else "MR"
    return "CT" if ct_range else "UNKNOWN"
