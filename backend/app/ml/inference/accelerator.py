"""Accelerator selection for the three MONAI segmentation pipelines."""

import os

import torch


def inference_device():
    selection = os.getenv("HEPATOCARE_ACCELERATOR", "auto")
    if selection == "tpu":
        import torch_xla
        import torch_xla.runtime as xr

        if xr.device_type() != "TPU":
            raise RuntimeError("Select a TPU runtime in Colab and reconnect.")
        return torch_xla.device()
    if selection not in ("gpu", "auto"):
        raise ValueError("Expected auto, gpu or tpu")
    if torch.cuda.is_available():
        return torch.device("cuda")
    if selection == "gpu":
        raise RuntimeError("No CUDA GPU available. Check the Colab runtime and quota.")
    return torch.device("cpu")


def window_device(device):
    # Keep checkpoint deserialization and dynamic MONAI stitching off XLA.
    return torch.device("cpu") if device.type == "xla" else device


def window_predictor(model, device):
    if device.type != "xla":
        return model

    def predict(batch):
        # One fixed-size patch per graph. Copying logits back synchronizes XLA.
        return model(batch.to(device)).cpu()

    return predict
