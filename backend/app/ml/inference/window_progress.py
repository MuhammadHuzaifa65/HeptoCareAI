"""Shared MONAI sliding-window progress helper for volumetric 3D models."""

from __future__ import annotations

from typing import Callable, Optional


ProgressCallback = Optional[Callable[[int, int, str], None]]


def run_sliding_window_with_progress(
    inp,
    roi_size: tuple[int, int, int],
    sw_batch_size: int,
    predictor,
    overlap: float,
    mode: str = "gaussian",
    padding_mode: str = "constant",
    stage_label: str = "Running 3D inference",
    progress_callback: ProgressCallback = None,
):
    from monai.inferers import sliding_window_inference
    from monai.inferers.utils import dense_patch_slices

    spatial_size = tuple(int(s) for s in inp.shape[2:])
    padded_size = [max(s, r) for s, r in zip(spatial_size, roi_size)]
    scan_interval = [max(int(r * (1.0 - overlap)), 1) for r in roi_size]
    total_windows = max(1, len(dense_patch_slices(padded_size, roi_size, scan_interval)))

    state = {"done": 0}
    if progress_callback:
        progress_callback(0, total_windows, f"{stage_label} (0/{total_windows} windows)")

    def _tracked_predictor(batch):
        out = predictor(batch)
        state["done"] += int(batch.shape[0])
        if progress_callback:
            done_clamped = min(state["done"], total_windows)
            progress_callback(
                done_clamped,
                total_windows,
                f"{stage_label} ({done_clamped}/{total_windows} windows)",
            )
        return out

    return sliding_window_inference(
        inputs=inp,
        roi_size=roi_size,
        sw_batch_size=sw_batch_size,
        predictor=_tracked_predictor,
        overlap=overlap,
        mode=mode,
        padding_mode=padding_mode,
    )
