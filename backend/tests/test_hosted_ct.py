from contextlib import contextmanager
from unittest.mock import patch

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.ml.inference.image_inference import analyze_medical_volume
from app.ml.model_registry import get_model_entry
from tests.test_imaging_pipeline import _make_nifti_bytes


@pytest.mark.parametrize("scenario", ["accepted", "unavailable", "invalid", "redirect", "local_only"])
def test_hosted_ct_and_local_fallback(monkeypatch, scenario):
    monkeypatch.setattr(settings, "CT_GPU_ENDPOINT", "https://research-gpu.example/infer")
    monkeypatch.setattr(settings, "CT_GPU_PROXY_TOKEN", SecretStr("test-proxy-token"))
    entry = get_model_entry("ct_liver_tumor_segmentation")
    calls = []

    def response_for(request):
        calls.append(request)
        assert request.headers["authorization"] == "Bearer test-proxy-token"
        body = request.read()
        assert b'filename="scan.nii.gz"' in body
        assert b"original_ct.nii.gz" not in body
        if scenario == "unavailable":
            raise httpx.ReadTimeout("simulated", request=request)
        if scenario == "redirect":
            return httpx.Response(303, headers={"Location": "https://other.example/infer"})
        if scenario == "invalid":
            return httpx.Response(200, json={"risk": "high"})
        return httpx.Response(200, json={
            "analysis_status": "ANALYSIS_COMPLETED", "processing_status": "completed",
            "uploaded_filename": "scan.nii.gz", "imaging_modality": "CT", "scan_format": "NIFTI",
            "detected_disease_task": entry.disease_name, "model_name": "SwinUNETR (LiTS 2017)",
            "model_version": entry.version, "disclaimer": "Test fixture",
            "findings": {"estimated_liver_volume_ml": 1200, "suspected_lesion_regions_count": 0},
        })

    @contextmanager
    def stream(method, url, **kwargs):
        with httpx.Client(transport=httpx.MockTransport(response_for)) as client:
            with client.stream(method, url, **kwargs) as response:
                yield response

    monkeypatch.setattr("app.ml.inference.remote_ct.httpx.stream", stream)
    with patch("app.ml.models.tumor_model.run_ct_tumor_segmentation",
               return_value={"disease_task": entry.disease_name, "liver_volume_ml": 1200}) as local:
        result = analyze_medical_volume(
            [("original_ct.nii.gz", _make_nifti_bytes())],
            requested_task="auto", allow_hosted_ct=scenario != "local_only",
        )
    assert len(calls) == int(scenario != "local_only")
    assert result.uploaded_filename == "original_ct.nii.gz"
    assert result.analysis_status == "ANALYSIS_COMPLETED"
    assert result.execution_location == ("hosted_gpu" if scenario == "accepted" else "local")
    assert local.call_count == int(scenario != "accepted")
