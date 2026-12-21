"""
Pretrained CT Liver & Suspected Hepatic Tumor Segmentation Model.

Model: Wafaamidouni/swinunetr-liver-tumor (SwinUNETR 3D, MIT)
Dataset: LiTS 2017 / MSD Task03 contrast-enhanced abdominal CT
Output classes: 0 = background, 1 = liver, 2 = suspected hepatic lesion/tumor
Task: Segmentation of liver and suspected hepatic lesion regions ONLY.
      Does NOT establish malignancy or cancer diagnosis.
"""

from __future__ import annotations

import inspect
import logging
from typing import Any, Optional

import numpy as np
import torch
from monai.networks.nets import SwinUNETR
from scipy import ndimage

from app.ml.inference.accelerator import inference_device, window_device, window_predictor
from app.ml.inference.window_progress import ProgressCallback, run_sliding_window_with_progress
from app.ml.model_registry import get_model_entry
from app.ml.models.visualization import render_segmentation_overlay_b64
from app.ml.preprocessing.ct_preprocessor import preprocess_for_swinunetr_lits
from app.ml.preprocessing.dicom_processor import LoadedVolume

logger = logging.getLogger(__name__)

_MODEL_ID = "ct_liver_tumor_segmentation"
_cached_model: Optional[SwinUNETR] = None
_cached_device: Optional[torch.device] = None


def load_ct_tumor_model(device: Optional[torch.device] = None) -> tuple[Optional[SwinUNETR], Optional[str]]:
    global _cached_model, _cached_device
    entry = get_model_entry(_MODEL_ID)
    if entry is None or not entry.is_downloaded():
        return None, "Pretrained checkpoint for LiTS SwinUNETR liver-tumor model is not downloaded."

    target_device = device or inference_device()
    if _cached_model is not None and _cached_device == target_device:
        return _cached_model, None

    if not entry.verify_checksum():
        return None, "Checksum verification failed for LiTS SwinUNETR checkpoint."

    # MONAI delegates to PyTorch scaled dot product attention, keeping FP32 and full resolution.
    options = {}
    if target_device.type == "cpu" and "use_flash_attention" in inspect.signature(SwinUNETR).parameters:
        options["use_flash_attention"] = True
    model = SwinUNETR(
        in_channels=1,
        out_channels=3,
        feature_size=48,
        use_checkpoint=False,
        spatial_dims=3,
        **options,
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
    logger.info("Loaded Wafaamidouni/swinunetr-liver-tumor (SwinUNETR) on %s.", target_device)
    return _cached_model, None


def run_ct_tumor_segmentation(
    loaded: LoadedVolume,
    progress_callback: ProgressCallback = None,
) -> dict[str, Any]:
    entry = get_model_entry(_MODEL_ID)
    device = inference_device()
    if progress_callback:
        progress_callback(0, 1, "Loading SwinUNETR LiTS weights...")
    model, err = load_ct_tumor_model(device=device)
    if model is None:
        return {
            "weights_missing": True,
            "error": err,
            "disease_task": entry.disease_name if entry else "Liver Tumors / Suspected Hepatic Lesions (CT)",
            "model_name": "SwinUNETR (LiTS 2017)",
            "model_version": entry.version if entry else "v4",
            "model_source": entry.source_url if entry else "",
            "published_validation": entry.published_metrics if entry else {},
        }

    if progress_callback:
        progress_callback(0, 1, "Preprocessing CT Hounsfield Units & cropping body ROI...")
    prep_tensor = preprocess_for_swinunetr_lits(loaded)
    inp = prep_tensor.as_tensor().unsqueeze(0).to(window_device(device))

    overlap = 0.08 if device.type == "cpu" else 0.25
    with torch.inference_mode():
        logits = run_sliding_window_with_progress(
            inp=inp,
            roi_size=(96, 96, 64),
            sw_batch_size=2 if device.type == "cuda" else 1,
            predictor=window_predictor(model, device),
            overlap=overlap,
            mode="gaussian",
            stage_label="Running SwinUNETR 3D inference",
            progress_callback=progress_callback,
        )
        mask_xyz = torch.argmax(logits[0], dim=0).cpu().numpy()

    # Keep the largest 26-connected liver component, leaving lesion labels intact.
    liver_only = mask_xyz == 1
    components, count = ndimage.label(liver_only, structure=np.ones((3, 3, 3), dtype=bool))
    if count > 1:
        largest = np.bincount(components.ravel())[1:].argmax() + 1
        liver_only = components == largest
    lesion_mask = mask_xyz == 2
    total_liver_mask = liver_only | lesion_mask

    voxel_ml = 1.5 * 1.5 * 2.0 / 1000.0
    liver_voxels = int(np.sum(total_liver_mask))
    lesion_voxels = int(np.sum(lesion_mask))

    labeled_lesions, num_components = ndimage.label(lesion_mask)
    significant_components = 0
    if num_components > 0:
        sizes = ndimage.sum(lesion_mask, labeled_lesions, range(1, num_components + 1))
        significant_components = int(np.sum(np.asarray(sizes) >= 4))

    liver_volume_ml = round(liver_voxels * voxel_ml, 1)
    lesion_volume_ml = round(lesion_voxels * voxel_ml, 2)
    lesion_burden_pct = round((lesion_voxels / max(liver_voxels, 1)) * 100.0, 2)

    vis_hu = prep_tensor[0].detach().cpu().numpy() * 450.0 - 200.0
    vis_b64 = render_segmentation_overlay_b64(
        vol_xyz=vis_hu,
        liver_mask_xyz=liver_only,
        lesion_mask_xyz=lesion_mask,
        is_ct=True,
    )

    if lesion_voxels > 0 and significant_components > 0:
        prediction_text = (
            f"Suspected hepatic lesion region(s) segmented: {significant_components} region(s), "
            f"estimated volume {lesion_volume_ml:.2f} mL ({lesion_burden_pct:.2f}% of segmented liver)"
        )
        explanation = (
            f"3D SwinUNETR segmented {liver_volume_ml:.1f} mL total liver volume and identified "
            f"{significant_components} suspected lesion focus/foci ({lesion_volume_ml:.2f} mL). "
            "Suspected lesion segmentation requires diagnostic radiology & clinical correlation "
            "and does NOT confirm malignancy."
        )
    else:
        prediction_text = (
            f"No focal hepatic lesion segmented in liver ROI ({liver_volume_ml:.1f} mL)"
        )
        explanation = (
            f"3D SwinUNETR segmented {liver_volume_ml:.1f} mL total liver volume without focal "
            "lesion voxels above model threshold. Per clinical safety guidelines, absence of segmented "
            "lesions does not certify a healthy liver or rule out diffuse disease or small lesions."
        )

    return {
        "weights_missing": False,
        "task_type": "lesion_segmentation",
        "disease_task": entry.disease_name,
        "prediction": prediction_text,
        "liver_volume_ml": liver_volume_ml,
        "model_name": "SwinUNETR (LiTS 2017)",
        "model_version": entry.version,
        "model_source": entry.source_url,
        "published_validation": entry.published_metrics,
        "explanation": explanation,
        "warnings": [entry.limitations],
        "findings": {
            "estimated_liver_volume_ml": liver_volume_ml,
            "suspected_lesion_regions_count": significant_components,
            "suspected_lesion_voxels": lesion_voxels,
            "suspected_lesion_volume_ml": lesion_volume_ml,
            "lesion_to_liver_volume_pct": lesion_burden_pct,
            "resampled_spacing_mm": [1.5, 1.5, 2.0],
        },
        "visualization_base64": vis_b64,
    }
