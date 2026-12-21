import json
import sys
from types import SimpleNamespace

import torch
from app.ml.inference.accelerator import inference_device, window_predictor, window_device
import colab_batch
import pytest


def test_accelerators(monkeypatch):
    monkeypatch.delenv("HEPATOCARE_ACCELERATOR", raising=False)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    assert inference_device().type == "cpu"
    monkeypatch.setenv("HEPATOCARE_ACCELERATOR", "gpu")
    with pytest.raises(RuntimeError):
        inference_device()
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    assert inference_device().type == "cuda"
    monkeypatch.setenv("HEPATOCARE_ACCELERATOR", "tpu")
    runtime = SimpleNamespace(device_type=lambda: "TPU")
    xla = SimpleNamespace(runtime=runtime, device=lambda: torch.device("xla"))
    monkeypatch.setitem(sys.modules, "torch_xla", xla)
    monkeypatch.setitem(sys.modules, "torch_xla.runtime", runtime)
    device = inference_device()
    assert window_device(device).type == "cpu"
    batch = SimpleNamespace(to=lambda d: torch.ones(1) if d == device else None)
    assert window_predictor(lambda x: x + 1, device)(batch).item() == 2


def test_resume(tmp_path, monkeypatch):
    monkeypatch.setenv("HEPATOCARE_ACCELERATOR", "auto")
    monkeypatch.setattr(colab_batch, "inference_device", lambda: "cuda")
    monkeypatch.setattr(colab_batch, "download_and_verify", lambda ids: 0)
    scan = tmp_path / "sample.nii"
    scan.write_bytes(b"invalid")
    def run():
        colab_batch.run_batch(tmp_path, "liver_tumors", "gpu")
    run()
    target = tmp_path / "results/liver_tumors/sample.nii.json"
    record = json.loads(target.read_text())
    assert record["analysis_status"] == "NOT_ANALYZED"
    record["analysis_status"] = "ANALYSIS_COMPLETED"
    target.write_text(json.dumps(record))
    run()
    assert json.loads(target.read_text()) == record
    scan.write_bytes(b"changed")
    run()
    assert json.loads(target.read_text())["signature"] != record["signature"]
