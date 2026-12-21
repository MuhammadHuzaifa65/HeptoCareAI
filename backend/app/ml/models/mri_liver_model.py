"""
Pretrained T1/T2 MRI Whole-Liver Anatomical Segmentation Model.

Model: MIC-DKFZ/nnUNet_cirrmri600 (Dataset197_LiverCirrMRI, 3D PlainConvUNet, CC-BY-4.0)
Dataset: CirrMRI600+ (676 clinical T1- and T2-weighted MRI scans)
Task: Whole-liver anatomical segmentation on T1/T2 MRI ONLY.
      Does NOT diagnose liver cirrhosis, fibrosis stage, or cancer.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

import numpy as np
import torch
import torch.nn as nn
from dynamic_network_architectures.architectures.unet import PlainConvUNet
from safetensors.torch import load_file

from app.ml.inference.accelerator import inference_device, window_device, window_predictor
from app.ml.inference.window_progress import ProgressCallback, run_sliding_window_with_progress
from app.ml.model_registry import get_model_entry
from app.ml.models.visualization import render_segmentation_overlay_b64
from app.ml.preprocessing.dicom_processor import LoadedVolume
from app.ml.preprocessing.mri_preprocessor import preprocess_for_nnunet_cirrmri

logger = logging.getLogger(__name__)

_MODEL_ID = "mri_liver_segmentation"
_cached_model: Optional[nn.Module] = None
_cached_device: Optional[torch.device] = None


class _FullResUNetWrapper(nn.Module):
    """Wraps PlainConvUNet(deep_supervision=True) to return the full-resolution head."""

    def __init__(self, net: PlainConvUNet):
        super().__init__()
        self.net = net

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = self.net(x)
        return out[0] if isinstance(out, (list, tuple)) else out


def load_mri_liver_model(device: Optional[torch.device] = None) -> tuple[Optional[nn.Module], Optional[str]]:
    global _cached_model, _cached_device
    entry = get_model_entry(_MODEL_ID)
    if entry is None or not entry.is_downloaded():
        return None, "Pretrained checkpoint for MIC-DKFZ/nnUNet_cirrmri600 is not downloaded."

    if not entry.verify_checksum():
        return None, "Checksum verification failed for nnUNet_cirrmri600 safetensors checkpoint."

    target_device = device or inference_device()
    if _cached_model is not None and _cached_device == target_device:
        return _cached_model, None

    unet = PlainConvUNet(
        input_channels=1,
        n_stages=6,
        features_per_stage=[32, 64, 128, 256, 320, 320],
        conv_op=nn.Conv3d,
        kernel_sizes=[[3, 3, 3]] * 6,
        strides=[[1, 1, 1], [2, 2, 2], [2, 2, 2], [2, 2, 2], [2, 2, 2], [1, 2, 2]],
        n_conv_per_stage=[2] * 6,
        num_classes=2,
        n_conv_per_stage_decoder=[2] * 5,
        conv_bias=True,
        norm_op=nn.InstanceNorm3d,
        norm_op_kwargs={"eps": 1e-5, "affine": True},
        nonlin=nn.LeakyReLU,
        nonlin_kwargs={"inplace": True},
        deep_supervision=True,
    )

    raw_sd = load_file(str(entry.checkpoint_path), device=str(window_device(target_device)))
    state_dict = {k: v for k, v in raw_sd.items() if k != "__nnunet_checkpoint_state__"}
    missing, unexpected = unet.load_state_dict(state_dict, strict=False)
    non_alias_missing = [
        k for k in missing if "all_modules" not in k and not k.startswith("decoder.encoder.")
    ]
    if unexpected or non_alias_missing:
        return None, f"Unexpected checkpoint mismatch in nnUNet_cirrmri600: {non_alias_missing or unexpected}"

    wrapper = _FullResUNetWrapper(unet).to(target_device)
    wrapper.eval()
    _cached_model = wrapper
    _cached_device = target_device
    logger.info("Loaded MIC-DKFZ/nnUNet_cirrmri600 (PlainConvUNet) on %s.", target_device)
    return _cached_model, None


def run_mri_liver_segmentation(
    loaded: LoadedVolume,
    progress_callback: ProgressCallback = None,
) -> dict[str, Any]:
    entry = get_model_entry(_MODEL_ID)
    device = inference_device()
    if progress_callback:
        progress_callback(0, 1, "Loading nnU-Net CirrMRI600+ weights...")
    model, err = load_mri_liver_model(device=device)
    if model is None:
        return {
            "weights_missing": True,
            "error": err,
            "disease_task": entry.disease_name if entry else "Whole-Liver Anatomical Segmentation (T1/T2 MRI)",
            "model_name": "nnU-Net v2 PlainConvUNet (CirrMRI600+)",
            "model_version": entry.version if entry else "Dataset197_LiverCirrMRI",
            "model_source": entry.source_url if entry else "",
            "published_validation": entry.published_metrics if entry else {},
        }

    if progress_callback:
        progress_callback(0, 1, "Preprocessing MRI Z-score volume...")
    inp_zyx, target_spacing_xyz = preprocess_for_nnunet_cirrmri(loaded)
    inp_zyx = inp_zyx.to(window_device(device))

    overlap = 0.10 if device.type == "cpu" else 0.25
    with torch.inference_mode():
        logits = run_sliding_window_with_progress(
            inp=inp_zyx,
            roi_size=(80, 160, 192),
            sw_batch_size=1,
            predictor=window_predictor(model, device),
            overlap=overlap,
            mode="gaussian",
            stage_label="Segmenting MRI liver anatomy (nnU-Net)",
            progress_callback=progress_callback,
        )
        mask_zyx = (torch.argmax(logits[0], dim=0) == 1).cpu().numpy()

    mask_xyz = np.transpose(mask_zyx, (2, 1, 0))
    vol_xyz = np.transpose(inp_zyx[0, 0].cpu().numpy(), (2, 1, 0))

    voxel_count = int(np.sum(mask_xyz))
    voxel_ml = (target_spacing_xyz[0] * target_spacing_xyz[1] * target_spacing_xyz[2]) / 1000.0
    liver_volume_ml = round(voxel_count * voxel_ml, 1)

    vis_b64 = render_segmentation_overlay_b64(
        vol_xyz=vol_xyz,
        liver_mask_xyz=mask_xyz,
        lesion_mask_xyz=None,
        is_ct=False,
    )

    return {
        "weights_missing": False,
        "task_type": "anatomical_segmentation",
        "disease_task": entry.disease_name,
        "prediction": (
            f"Whole-liver MRI anatomy segmented ({liver_volume_ml:.1f} mL)"
            if voxel_count > 0
            else "No liver region segmented"
        ),
        "liver_volume_ml": liver_volume_ml,
        "model_name": "nnU-Net v2 PlainConvUNet (CirrMRI600+)",
        "model_version": entry.version,
        "model_source": entry.source_url,
        "published_validation": entry.published_metrics,
        "explanation": (
            f"nnU-Net 3D PlainConvUNet (trained on CirrMRI600+ T1/T2 MRI) segmented "
            f"{voxel_count:,} liver voxels (estimated volume {liver_volume_ml:.1f} mL). "
            "This anatomical segmentation delineates the liver boundary and does NOT classify "
            "cirrhosis, fibrosis stage, or hepatic tumors."
        ),
        "warnings": [entry.limitations],
        "findings": {
            "segmented_liver_voxels": voxel_count,
            "estimated_liver_volume_ml": liver_volume_ml,
            "mri_sequence_detected": loaded.mri_sequence_hint or "UNKNOWN",
            "resampled_spacing_mm": [round(s, 3) for s in target_spacing_xyz],
        },
        "visualization_base64": vis_b64,
    }
