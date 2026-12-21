"""
MRI-specific medical preprocessing pipeline for HepatoCare AI.

Validates MRI modality and sequence compatibility (T1 / T2 weighted),
rejects unsupported sequences (DWI, ADC, localizers, etc.), and applies
per-volume Z-score normalization and target spacing for MIC-DKFZ/nnUNet_cirrmri600.
"""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np

from app.ml.preprocessing.dicom_processor import LoadedVolume

# torch / MONAI are imported lazily inside preprocess_for_nnunet_cirrmri (keeps server startup fast).

SUPPORTED_MRI_SEQUENCES = {"T1", "T2", "UNKNOWN"}
UNSUPPORTED_MRI_SEQUENCES = {"DWI", "LOCALIZER", "UNSUPPORTED_SPECIALIZED"}


@dataclass
class MRIValidationResult:
    valid_mri: bool
    sequence: str
    reason: str


def validate_mri_volume(loaded: LoadedVolume) -> MRIValidationResult:
    if loaded.modality != "MR":
        return MRIValidationResult(
            valid_mri=False,
            sequence="INVALID",
            reason=f"Expected MRI ('MR') modality, received '{loaded.modality}'.",
        )

    seq = (loaded.mri_sequence_hint or "UNKNOWN").upper()
    if seq in UNSUPPORTED_MRI_SEQUENCES:
        return MRIValidationResult(
            valid_mri=False,
            sequence=seq,
            reason=(
                f"MRI sequence '{seq}' is not supported by the validated T1/T2 CirrMRI600+ "
                "whole-liver segmentation model."
            ),
        )

    vol = loaded.volume
    if float(np.std(vol)) < 1e-3:
        return MRIValidationResult(
            valid_mri=False,
            sequence=seq,
            reason="MRI volume has near-zero intensity variance.",
        )

    return MRIValidationResult(
        valid_mri=True,
        sequence=seq,
        reason=f"MRI volume validated (sequence={seq}).",
    )


def preprocess_for_nnunet_cirrmri(loaded: LoadedVolume):
    """
    Preprocess 3D T1/T2 abdominal MRI volume according to Dataset197_LiverCirrMRI plans.json:
    - Target spacing: (Z=2.2000014781951904, Y=1.125, X=1.125) mm
    - Note: LoadedVolume is (X, Y, Z) with RAS orientation; resample to (1.125, 1.125, 2.2000015),
      then transpose to nnU-Net (Z, Y, X) and apply per-image ZScoreNormalization.
    """
    import torch
    from monai.data import MetaTensor
    from monai.transforms import Spacing

    target_spacing_xyz = (1.125, 1.125, 2.2000014781951904)
    tensor = torch.from_numpy(loaded.volume).unsqueeze(0).float()  # (1, X, Y, Z)
    meta = MetaTensor(tensor, affine=torch.tensor(loaded.affine, dtype=torch.float64))
    resampled = Spacing(pixdim=target_spacing_xyz, mode="bilinear")(meta)

    arr_xyz = resampled[0].detach().cpu().numpy().astype(np.float32)
    # Convert (X, Y, Z) -> (Z, Y, X) expected by nnU-Net 3d_fullres PlainConvUNet
    arr_zyx = np.transpose(arr_xyz, (2, 1, 0)).copy()

    mean = float(np.mean(arr_zyx))
    std = float(np.std(arr_zyx))
    norm_zyx = (arr_zyx - mean) / max(std, 1e-8)

    out_tensor = torch.from_numpy(norm_zyx).unsqueeze(0).unsqueeze(0).float()  # (1, 1, Z, Y, X)
    return out_tensor, target_spacing_xyz
