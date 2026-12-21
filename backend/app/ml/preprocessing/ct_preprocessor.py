"""
CT-specific medical preprocessing pipeline for HepatoCare AI.

Validates CT modality and Hounsfield Unit (HU) integrity, crops empty air
margins before resampling (greatly accelerating CPU preprocessing and reducing
unnecessary background sliding windows), then applies exact model-specific
transforms required by:
1. MONAI/wholeBody_ct_segmentation (SegResNet)
2. Wafaamidouni/swinunetr-liver-tumor (SwinUNETR LiTS)
"""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np

from app.ml.preprocessing.dicom_processor import LoadedVolume

# NOTE: torch / MONAI are imported lazily inside the functions below so that starting the
# web server does not pay their (~30 s on CPU-only Windows) import cost.


@dataclass
class CTValidationResult:
    valid_hu: bool
    reason: str
    hu_min: float
    hu_max: float


def validate_ct_volume(loaded: LoadedVolume) -> CTValidationResult:
    """
    Validate CT modality and check whether intensities plausibly represent Hounsfield Units.
    Rejects 0-255 uint8 photo screenshots or arbitrary non-HU ranges disguised as CT.
    """
    if loaded.modality != "CT":
        return CTValidationResult(
            valid_hu=False,
            reason=f"Expected CT modality, received '{loaded.modality}'.",
            hu_min=0.0,
            hu_max=0.0,
        )

    vol = loaded.volume
    vmin = float(np.min(vol))
    vmax = float(np.max(vol))

    if vmax - vmin < 50.0:
        return CTValidationResult(
            valid_hu=False,
            reason="CT intensity range is too narrow/flat to represent diagnostic tissue attenuation.",
            hu_min=vmin,
            hu_max=vmax,
        )

    if vmin >= 0.0 and vmax <= 255.0:
        return CTValidationResult(
            valid_hu=False,
            reason=(
                "Volume values fall in [0, 255] without negative Hounsfield Units (air/background). "
                "True CT Hounsfield Units (RescaleSlope/RescaleIntercept applied) are required."
            ),
            hu_min=vmin,
            hu_max=vmax,
        )

    return CTValidationResult(valid_hu=True, reason="Valid CT Hounsfield Unit volume.", hu_min=vmin, hu_max=vmax)


def _to_meta_tensor(loaded: LoadedVolume):
    import torch
    from monai.data import MetaTensor

    tensor = torch.from_numpy(loaded.volume).unsqueeze(0).float()  # (1, X, Y, Z)
    return MetaTensor(tensor, affine=torch.tensor(loaded.affine, dtype=torch.float64))


def preprocess_for_wholebody_ct(loaded: LoadedVolume):
    """
    Exact preprocessing from MONAI/wholeBody_ct_segmentation configs/inference.json (lowres 3mm variant),
    cropping outer air (<-300 HU) prior to resampling for faster CPU inference while preserving affine.
    Returns (normalized_meta_tensor, hu_resampled_xyz_numpy).
    """
    from monai.transforms import Compose, CropForeground, NormalizeIntensity, ScaleIntensity, Spacing

    meta = _to_meta_tensor(loaded)
    if int((meta > -300.0).sum()) > 64:
        meta = CropForeground(select_fn=lambda x: x > -300.0, margin=(8, 8, 2))(meta)

    hu_resampled = Spacing(pixdim=(3.0, 3.0, 3.0), mode="bilinear")(meta)
    hu_np = hu_resampled[0].detach().cpu().numpy().astype(np.float32)

    normalized = Compose([
        NormalizeIntensity(nonzero=True),
        ScaleIntensity(minv=-1.0, maxv=1.0),
    ])(hu_resampled)
    return normalized, hu_np


def preprocess_for_swinunetr_lits(loaded: LoadedVolume):
    """
    Exact preprocessing from Wafaamidouni/swinunetr-liver-tumor README:
    Crop outer air (<-150 HU) before Spacing((1.5, 1.5, 2.0), bilinear) ->
    ScaleIntensityRange([-200, 250] -> [0, 1], clip=True).
    """
    from monai.transforms import Compose, CropForeground, ScaleIntensityRange, Spacing

    meta = _to_meta_tensor(loaded)
    foreground = loaded.volume > -150.0
    if np.count_nonzero(foreground) > 64:
        occupied = [np.flatnonzero(foreground.any(axis=axes)) for axes in ((1, 2), (0, 2), (0, 1))]
        margin = np.asarray((10, 10, 2))
        start = np.asarray([indices[0] for indices in occupied]) - margin
        end = np.asarray([indices[-1] for indices in occupied]) + margin + 1
        meta = CropForeground().crop_pad(meta, start, end)
    del foreground

    transforms = Compose([
        Spacing(pixdim=(1.5, 1.5, 2.0), mode="bilinear"),
        ScaleIntensityRange(a_min=-200.0, a_max=250.0, b_min=0.0, b_max=1.0, clip=True),
    ])
    return transforms(meta)
