"""
Pretrained CT Whole-Liver Anatomical Segmentation Model.

Model: MONAI/wholeBody_ct_segmentation (SegResNet 3D, Apache-2.0)
Dataset: TotalSegmentator (104 whole-body classes; Label 5 = Liver)
Task: Anatomical whole-liver region segmentation on CT scans ONLY.
      Does NOT diagnose liver disease.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

import numpy as np
import torch
from monai.networks.nets import SegResNet

from app.ml.inference.accelerator import inference_device, window_device, window_predictor
from app.ml.inference.window_progress import ProgressCallback, run_sliding_window_with_progress
from app.ml.model_registry import get_model_entry
from app.ml.models.visualization import render_segmentation_overlay_b64
from app.ml.preprocessing.ct_preprocessor import preprocess_for_wholebody_ct
from app.ml.preprocessing.dicom_processor import LoadedVolume

logger = logging.getLogger(__name__)

_MODEL_ID = "ct_liver_segmentation"
_LIVER_LABEL_INDEX = 5  # TotalSegmentator / MONAI metadata.json label 5 = liver
_cached_model: Optional[SegResNet] = None
_cached_device: Optional[torch.device] = None


def load_ct_liver_model(device: Optional[torch.device] = None) -> tuple[Optional[SegResNet], Optional[str]]:
    global _cached_model, _cached_device
    entry = get_model_entry(_MODEL_ID)
    if entry is None or not entry.is_downloaded():
        return None, "Pretrained checkpoint for MONAI wholeBody_ct_segmentation is not downloaded."

    if not entry.verify_checksum():
        return None, "Checksum verification failed for MONAI wholeBody_ct_segmentation checkpoint."

    target_device = device or inference_device()
    if _cached_model is not None and _cached_device == target_device:
        return _cached_model, None

    model = SegResNet(
        spatial_dims=3,
        in_channels=1,
        out_channels=105,
        init_filters=32,
        blocks_down=(1, 2, 2, 4),
        blocks_up=(1, 1, 1),
        dropout_prob=0.2,
    )
    # File-backed CPU weights avoid a second resident checkpoint on small hosts.
    mapped = target_device.type == "cpu"
    state_dict = torch.load(
        entry.checkpoint_path, map_location=window_device(target_device),
        weights_only=True, mmap=mapped,
    )
    model.load_state_dict(state_dict, strict=True, assign=mapped)
    model.to(target_device)
    model.eval()

    _cached_model = model
    _cached_device = target_device
    logger.info("Loaded MONAI wholeBody_ct_segmentation (SegResNet) on %s.", target_device)
    return _cached_model, None


def run_ct_liver_segmentation(
    loaded: LoadedVolume,
    progress_callback: ProgressCallback = None,
) -> dict[str, Any]:
    entry = get_model_entry(_MODEL_ID)
    device = inference_device()
    if progress_callback:
        progress_callback(0, 1, "Loading MONAI SegResNet weights...")
    model, err = load_ct_liver_model(device=device)
    if model is None:
        return {
            "weights_missing": True,
            "error": err,
            "disease_task": entry.disease_name if entry else "Whole-Liver Anatomical Segmentation (CT)",
            "model_name": "MONAI wholeBody_ct_segmentation (SegResNet)",
            "model_version": entry.version if entry else "0.2.7",
            "model_source": entry.source_url if entry else "",
            "published_validation": entry.published_metrics if entry else {},
        }

    if progress_callback:
        progress_callback(0, 1, "Preprocessing CT Hounsfield Units (3.0 mm grid)...")
    prep_tensor, hu_resampled = preprocess_for_wholebody_ct(loaded)
    inp = prep_tensor.as_tensor().unsqueeze(0).to(window_device(device))

    overlap = 0.10 if device.type == "cpu" else 0.25
    with torch.inference_mode():
        logits = run_sliding_window_with_progress(
            inp=inp,
            roi_size=(96, 96, 96),
            sw_batch_size=1,
            predictor=window_predictor(model, device),
            overlap=overlap,
            mode="gaussian",
            padding_mode="replicate",
            stage_label="Segmenting liver anatomy (SegResNet)",
            progress_callback=progress_callback,
        )
        pred_labels = torch.argmax(logits, dim=1)[0].cpu().numpy()

    liver_mask = pred_labels == _LIVER_LABEL_INDEX
    voxel_count = int(np.sum(liver_mask))
    liver_volume_ml = round(voxel_count * 27.0 / 1000.0, 1)

    hu_vals = hu_resampled[liver_mask]
    mean_hu = round(float(np.mean(hu_vals)), 1) if hu_vals.size > 0 else None
    median_hu = round(float(np.median(hu_vals)), 1) if hu_vals.size > 0 else None

    vis_b64 = render_segmentation_overlay_b64(
        vol_xyz=hu_resampled,
        liver_mask_xyz=liver_mask,
        lesion_mask_xyz=None,
        is_ct=True,
    )

    return {
        "weights_missing": False,
        "task_type": "anatomical_segmentation",
        "disease_task": entry.disease_name,
        "prediction": (
            f"Whole-liver anatomy segmented ({liver_volume_ml:.1f} mL)"
            if voxel_count > 0
            else "No liver region segmented"
        ),
        "liver_volume_ml": liver_volume_ml,
        "model_name": "MONAI wholeBody_ct_segmentation (SegResNet)",
        "model_version": entry.version,
        "model_source": entry.source_url,
        "published_validation": entry.published_metrics,
        "explanation": (
            f"3D SegResNet segmented {voxel_count:,} liver voxels (resampled 3.0 mm isotropic grid, "
            f"estimated volume {liver_volume_ml:.1f} mL). This anatomical segmentation delineates "
            "the liver boundary and does not diagnose fatty liver, cirrhosis, or cancer."
        ),
        "warnings": [entry.limitations],
        "findings": {
            "segmented_liver_voxels": voxel_count,
            "estimated_liver_volume_ml": liver_volume_ml,
            "mean_liver_attenuation_hu": mean_hu,
            "median_liver_attenuation_hu": median_hu,
            "resampled_spacing_mm": [3.0, 3.0, 3.0],
        },
        "visualization_base64": vis_b64,
    }
