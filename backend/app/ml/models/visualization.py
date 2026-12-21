"""
Shared 2D axial slice overlay renderer for 3D liver/lesion segmentation outputs.
Produces a compact base64 PNG data URL with no patient PHI.
"""

from __future__ import annotations

import base64
import io
from typing import Optional

import numpy as np
from PIL import Image


def render_segmentation_overlay_b64(
    vol_xyz: np.ndarray,
    liver_mask_xyz: np.ndarray,
    lesion_mask_xyz: Optional[np.ndarray] = None,
    is_ct: bool = True,
) -> Optional[str]:
    """
    Render the axial slice (Z-axis) with the largest lesion (if present) or largest liver
    cross-section, overlaid with liver (teal) and suspected lesion (red) masks.
    """
    if vol_xyz.ndim != 3 or vol_xyz.shape[2] == 0:
        return None

    z_idx: int
    if lesion_mask_xyz is not None and int(np.sum(lesion_mask_xyz)) > 0:
        counts = np.sum(lesion_mask_xyz, axis=(0, 1))
        z_idx = int(np.argmax(counts))
    elif int(np.sum(liver_mask_xyz)) > 0:
        counts = np.sum(liver_mask_xyz, axis=(0, 1))
        z_idx = int(np.argmax(counts))
    else:
        z_idx = vol_xyz.shape[2] // 2

    sl = vol_xyz[:, :, z_idx].T  # (Y, X) for axial display
    liv = liver_mask_xyz[:, :, z_idx].T
    les = lesion_mask_xyz[:, :, z_idx].T if lesion_mask_xyz is not None else None

    if is_ct:
        # Soft-tissue window [-150, 250] HU -> [0, 255]
        norm = np.clip((sl - (-150.0)) / 400.0, 0.0, 1.0)
    else:
        p1, p99 = np.percentile(sl, [1, 99])
        denom = max(float(p99 - p1), 1e-5)
        norm = np.clip((sl - float(p1)) / denom, 0.0, 1.0)

    gray = (norm * 255.0).astype(np.float32)
    rgb = np.stack([gray, gray, gray], axis=-1)

    # Teal overlay for liver mask
    if np.any(liv):
        rgb[liv, 0] = rgb[liv, 0] * 0.55 + 20.0 * 0.45
        rgb[liv, 1] = rgb[liv, 1] * 0.55 + 184.0 * 0.45
        rgb[liv, 2] = rgb[liv, 2] * 0.55 + 166.0 * 0.45

    # Red overlay for suspected lesion mask
    if les is not None and np.any(les):
        rgb[les, 0] = rgb[les, 0] * 0.35 + 239.0 * 0.65
        rgb[les, 1] = rgb[les, 1] * 0.35 + 68.0 * 0.65
        rgb[les, 2] = rgb[les, 2] * 0.35 + 68.0 * 0.65

    img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), mode="RGB")
    # Upscale small resampled slices smoothly for readable preview
    target_w = max(256, min(512, img.width * 2))
    target_h = max(256, min(512, img.height * 2))
    img = img.resize((target_w, target_h), Image.Resampling.BILINEAR)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"
