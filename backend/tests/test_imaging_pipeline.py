"""
Comprehensive tests for the 3D medical imaging pipeline, DICOM/NIfTI processors,
pretrained model loading, safety states (ANALYSIS_COMPLETED / INCONCLUSIVE / NOT_ANALYZED),
async progress jobs, authentication, and security boundaries.
"""

from __future__ import annotations

import io
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import nibabel as nib
import numpy as np
import pydicom
import pytest
from fastapi.testclient import TestClient
from pydicom.dataset import FileDataset, FileMetaDataset

from app.core.security import create_access_token
from app.main import app
from app.ml.inference.image_inference import (
    TASK_CIRRHOSIS,
    TASK_CT_LIVER_SEG,
    TASK_FATTY_LIVER,
    TASK_MRI_LIVER_SEG,
    TASK_TUMOR,
    analyze_medical_volume,
)
from app.ml.model_registry import MODEL_REGISTRY
from app.ml.preprocessing.dicom_processor import load_dicom_series
from app.ml.preprocessing.nifti_processor import load_nifti_volume


@pytest.mark.parametrize("low,high,count", [(-300, 40, 5), (-150, 40, 6), (-160, 40, 5), (-1000, 40, 5)])
def test_nifti_modality_threshold_matches_interpolated_percentile(low, high, count):
    from app.ml.preprocessing.nifti_processor import _infer_nifti_modality

    volume = np.full(100, high, dtype=np.float32)
    volume[:count] = low
    expected = "CT" if np.percentile(volume, 5) <= -150.0 else "UNKNOWN"
    assert _infer_nifti_modality(volume, "scan.nii", None) == expected


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def auth_headers():
    token = create_access_token({"sub": "user_alpha", "email": "alpha@hepatocare.ai"})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def other_auth_headers():
    token = create_access_token({"sub": "user_beta", "email": "beta@hepatocare.ai"})
    return {"Authorization": f"Bearer {token}"}


def _make_dicom_slice(
    modality: str = "CT",
    z_pos: float = 0.0,
    instance_num: int = 1,
    study_uid: str = "1.2.840.10008.1.1",
    series_uid: str = "1.2.840.10008.1.2",
    slope: float = 1.0,
    intercept: float = -1024.0,
    rows: int = 64,
    cols: int = 64,
    with_pixels: bool = True,
    series_desc: str = "",
) -> bytes:
    file_meta = FileMetaDataset()
    file_meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.2"
    file_meta.MediaStorageSOPInstanceUID = f"1.2.3.{instance_num}"
    file_meta.TransferSyntaxUID = pydicom.uid.ExplicitVRLittleEndian

    buf = io.BytesIO()
    ds = FileDataset(buf, {}, file_meta=file_meta, preamble=b"\x00" * 128)
    ds.Modality = modality
    ds.PatientName = "PHI^HiddenName"
    ds.StudyInstanceUID = study_uid
    ds.SeriesInstanceUID = series_uid
    ds.InstanceNumber = instance_num
    ds.ImagePositionPatient = [0.0, 0.0, float(z_pos)]
    ds.ImageOrientationPatient = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0]
    ds.PixelSpacing = [1.5, 1.5]
    ds.SliceThickness = 3.0
    ds.RescaleSlope = slope
    ds.RescaleIntercept = intercept
    if series_desc:
        ds.SeriesDescription = series_desc

    ds.Rows = rows
    ds.Columns = cols
    ds.BitsAllocated = 16
    ds.BitsStored = 16
    ds.HighBit = 15
    ds.PixelRepresentation = 0
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"

    if with_pixels:
        if modality == "CT":
            # Raw stored pixels: 0 -> -1024 HU air, 1084 -> +60 HU liver parenchyma
            arr = np.zeros((rows, cols), dtype=np.uint16)
            arr[12:rows - 12, 12:cols - 12] = 1084
        else:
            arr = np.full((rows, cols), 400, dtype=np.uint16)
            arr[16:rows - 16, 16:cols - 16] = 900
        ds.PixelData = arr.tobytes()

    pydicom.dcmwrite(buf, ds, enforce_file_format=True)
    return buf.getvalue()


def _make_nifti_bytes(
    shape: tuple[int, int, int] = (48, 48, 12),
    spacing: tuple[float, float, float] = (3.0, 3.0, 3.0),
    is_ct: bool = True,
) -> bytes:
    rng = np.random.default_rng(12)
    if is_ct:
        vol = np.full(shape, -1000.0, dtype=np.float32)
        vol[8:-8, 8:-8, 2:-2] = 55.0 + rng.normal(0, 8.0, (shape[0] - 16, shape[1] - 16, shape[2] - 4))
    else:
        vol = np.full(shape, 10.0, dtype=np.float32)
        vol[8:-8, 8:-8, 2:-2] = 500.0 + rng.normal(0, 25.0, (shape[0] - 16, shape[1] - 16, shape[2] - 4))

    affine = np.diag([spacing[0], spacing[1], spacing[2], 1.0])
    img = nib.Nifti1Image(vol, affine)
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "vol.nii.gz"
        nib.save(img, str(p))
        return p.read_bytes()


def test_auto_modality_ambiguous_and_conflicting_nifti():
    ct = _make_nifti_bytes()
    assert load_nifti_volume(ct, "patient123.nii.gz").modality == "CT"
    for name, volume in [("mri.nii.gz", ct), ("unknown.nii.gz", _make_nifti_bytes(is_ct=False))]:
        result = analyze_medical_volume([(name, volume)], requested_task="auto")
        assert result.analysis_status == "NOT_ANALYZED"
        assert result.model_name is None


def test_auto_mri_routing():
    files = [(f"{i}.dcm", _make_dicom_slice(modality="MR", z_pos=3*i, instance_num=i+1,
             intercept=0, series_desc="T1_VIBE_AXIAL")) for i in range(10)]
    with patch("app.ml.models.mri_liver_model.run_mri_liver_segmentation",
               return_value={"weights_missing": True}) as runner:
        result = analyze_medical_volume(files, requested_task="auto")
        runner.assert_called_once()
        assert result.imaging_modality == "MR"
        assert result.analysis_status == "NOT_ANALYZED"


def test_1_valid_ct_dicom_series_validation():
    # Intentionally unsorted slices to verify spatial sorting by ImagePositionPatient
    slices = [
        (f"slice_{i}.dcm", _make_dicom_slice(modality="CT", z_pos=i * 3.0, instance_num=i + 1))
        for i in reversed(range(10))
    ]
    loaded = load_dicom_series(slices)
    assert not loaded.errors
    assert loaded.modality == "CT"
    assert loaded.is_complete_3d is True
    assert loaded.num_slices == 10
    assert loaded.has_slice_gaps is False
    assert loaded.volume.shape == (64, 64, 10)
    # RescaleIntercept=-1024 verified: min HU ~ -1024, max HU ~ +60
    assert float(loaded.volume.min()) <= -900.0
    assert float(loaded.volume.max()) >= 40.0


def test_2_valid_mri_dicom_series_and_unsupported_sequence():
    t1_slices = [
        (f"mr_{i}.dcm", _make_dicom_slice(modality="MR", z_pos=i * 3.0, instance_num=i + 1, intercept=0.0, series_desc="T1_VIBE_AXIAL"))
        for i in range(10)
    ]
    loaded_t1 = load_dicom_series(t1_slices)
    assert not loaded_t1.errors
    assert loaded_t1.modality == "MR"
    assert loaded_t1.mri_sequence_hint == "T1"
    assert loaded_t1.is_complete_3d is True

    dwi_slices = [
        (f"dwi_{i}.dcm", _make_dicom_slice(modality="MR", z_pos=i * 3.0, instance_num=i + 1, intercept=0.0, series_desc="ABDOMEN_DWI_B800"))
        for i in range(10)
    ]
    res = analyze_medical_volume(dwi_slices, requested_task=TASK_MRI_LIVER_SEG, declared_modality="MRI")
    assert res.analysis_status == "NOT_ANALYZED"
    assert "DWI" in res.explanation


def test_3_valid_nifti_volume_preserves_spacing_and_orientation():
    raw = _make_nifti_bytes(shape=(48, 48, 12), spacing=(2.5, 2.5, 4.0), is_ct=True)
    loaded = load_nifti_volume(raw, "abdomen_ct.nii.gz", declared_modality="CT")
    assert not loaded.errors
    assert loaded.source_format == "NIFTI"
    assert loaded.modality == "CT"
    assert loaded.is_complete_3d is True
    assert loaded.volume.shape == (48, 48, 12)
    assert pytest.approx(loaded.spacing_mm, rel=1e-3) == (2.5, 2.5, 4.0)


def test_4_and_5_pretrained_models_loaded_and_unsupported_diseases_return_not_analyzed():
    # Verify real downloaded & SHA256-verified pretrained models run on NIfTI CT volume (SegResNet is fast!)
    entry_ct = MODEL_REGISTRY["ct_liver_segmentation"]
    if entry_ct.is_downloaded():
        ct_raw = _make_nifti_bytes(shape=(48, 48, 12), spacing=(3.0, 3.0, 3.0), is_ct=True)
        res = analyze_medical_volume([("ct_abdomen.nii.gz", ct_raw)], requested_task=TASK_CT_LIVER_SEG, declared_modality="CT")
        assert res.analysis_status in ("ANALYSIS_COMPLETED", "INCONCLUSIVE")
        assert res.model_name is not None
        assert res.confidence is None  # Never fabricates per-patient diagnostic accuracy

    # Fatty Liver and Cirrhosis classifiers have no validated checkpoints -> must return NOT_ANALYZED
    ct_raw = _make_nifti_bytes(shape=(48, 48, 12), spacing=(3.0, 3.0, 3.0), is_ct=True)
    for unsupported_task in (TASK_FATTY_LIVER, TASK_CIRRHOSIS):
        res = analyze_medical_volume([("ct_abdomen.nii.gz", ct_raw)], requested_task=unsupported_task, declared_modality="CT")
        assert res.analysis_status == "NOT_ANALYZED"
        assert res.confidence is None


def test_6_unsupported_imaging_modality():
    us_slices = [
        (f"us_{i}.dcm", _make_dicom_slice(modality="US", z_pos=i * 2.0, instance_num=i + 1, intercept=0.0))
        for i in range(10)
    ]
    res = analyze_medical_volume(us_slices, requested_task=TASK_TUMOR)
    assert res.analysis_status == "NOT_ANALYZED"
    assert res.imaging_modality == "US"


def test_7_corrupted_dicom_file():
    res = analyze_medical_volume([("corrupt.dcm", b"NOT_A_REAL_DICOM_STREAM_0000")], requested_task=TASK_TUMOR)
    assert res.analysis_status == "NOT_ANALYZED"
    assert res.processing_status == "failed"


def test_8_incomplete_dicom_series():
    # Single DICOM slice -> INCONCLUSIVE (incomplete 3D volume)
    one_slice = [("slice_0.dcm", _make_dicom_slice(modality="CT", z_pos=0.0, instance_num=1))]
    res = analyze_medical_volume(one_slice, requested_task=TASK_CT_LIVER_SEG, declared_modality="CT")
    assert res.analysis_status == "INCONCLUSIVE"
    assert res.processing_status == "incomplete_scan"

    # Mixed SeriesInstanceUIDs -> NOT_ANALYZED / rejected
    mixed = [
        ("s1.dcm", _make_dicom_slice(series_uid="1.1.1", z_pos=0.0, instance_num=1)),
        ("s2.dcm", _make_dicom_slice(series_uid="2.2.2", z_pos=3.0, instance_num=2)),
    ]
    loaded_mixed = load_dicom_series(mixed)
    assert loaded_mixed.errors


def test_9_missing_model_weights_handled_gracefully():
    ct_raw = _make_nifti_bytes(shape=(48, 48, 12), spacing=(3.0, 3.0, 3.0), is_ct=True)
    with patch.object(MODEL_REGISTRY["ct_liver_segmentation"].__class__, "is_downloaded", return_value=False):
        res = analyze_medical_volume([("ct.nii.gz", ct_raw)], requested_task=TASK_CT_LIVER_SEG, declared_modality="CT")
    assert res.analysis_status == "NOT_ANALYZED"
    assert res.processing_status == "weights_missing"


def test_10_invalid_file_format_and_2d_image_safety(client, auth_headers):
    res = client.post(
        "/api/v1/uploads/analyze",
        files=[("files", ("notes.txt", b"plain text", "text/plain"))],
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["analysis_status"] == "NOT_ANALYZED"


def test_11_oversized_upload_rejected(client, auth_headers):
    with patch("app.api.uploads.MAX_BYTES", 1024):
        res = client.post(
            "/api/v1/uploads/medical-file",
            files={"file": ("big.pdf", b"%PDF-1.4\n" + b"0" * 2048, "application/pdf")},
            headers=auth_headers,
        )
        assert res.status_code == 413


def test_12_unauthenticated_and_user_isolation(client, auth_headers, other_auth_headers):
    # Unauthenticated requests blocked with 401
    for path in ("/api/v1/uploads/models", "/api/v1/uploads/analyses", "/api/v1/screening/history"):
        assert client.get(path).status_code == 401

    assert client.post("/api/v1/uploads/analyze", files=[("files", ("x.nii", b"0"))]).status_code == 401

    # Async job workflow + user-scoped access control
    ct_raw = _make_nifti_bytes(shape=(48, 48, 12), spacing=(3.0, 3.0, 3.0), is_ct=True)
    start = client.post(
        "/api/v1/uploads/analyze-async",
        files=[("files", ("scan.nii.gz", ct_raw, "application/gzip"))],
        data={"requested_task": TASK_CIRRHOSIS, "modality": "CT"},
        headers=auth_headers,
    )
    assert start.status_code == 200
    job_id = start.json()["job_id"]

    # Another user cannot read user_alpha's job
    forbidden = client.get(f"/api/v1/uploads/jobs/{job_id}", headers=other_auth_headers)
    assert forbidden.status_code == 404

    # Owner polls until completion
    final_job = start.json()
    for _ in range(30):
        if final_job["status"] in ("completed", "failed"):
            break
        time.sleep(0.1)
        final_job = client.get(f"/api/v1/uploads/jobs/{job_id}", headers=auth_headers).json()

    assert final_job["status"] == "completed"
    assert final_job["result"]["analysis_status"] == "NOT_ANALYZED"
    analysis_id = final_job["result"]["analysis_id"]
    assert client.get(f"/api/v1/uploads/analysis/{analysis_id}", headers=other_auth_headers).status_code == 404
    assert client.get(f"/api/v1/uploads/analysis/{analysis_id}", headers=auth_headers).status_code == 200

def test_same_scan_reuses_job_and_decodes_once(monkeypatch):
    from threading import Event
    from app.services import upload_service as service
    from app.ml.inference import image_inference

    monkeypatch.setattr(service, "_ANALYSIS_JOBS", {})
    files = [("scan.nii.gz", _make_nifti_bytes())]
    resume = Event()

    def run(*args, **kwargs):
        assert resume.wait(10)
        return {"disease_task": "Test segmentation", "liver_volume_ml": 1200,
                "prediction": "test", "model_name": "stub"}

    with patch.object(image_inference, "load_nifti_volume", wraps=load_nifti_volume) as decode, \
         patch.object(service, "load_nifti_volume", side_effect=AssertionError("duplicate decode")), \
         patch("app.ml.models.tumor_model.run_ct_tumor_segmentation", side_effect=run):
        job = service.start_scan_analysis_job(files, "owner")
        try:
            assert service.start_scan_analysis_job(files, "owner").job_id == job.job_id
        finally:
            resume.set()
        for _ in range(200):
            final = service.get_scan_analysis_job(job.job_id, "owner")
            if final.status in ("completed", "failed"):
                break
            time.sleep(0.05)
        assert final.status == "completed" and final.validation_info.valid
        service._ANALYSIS_JOBS.clear()  # A server restart clears in-memory jobs.
        cached = service.start_scan_analysis_job(files, "owner")
        assert cached.reused and cached.result == final.result
        assert service.get_scan_analysis_job(cached.job_id, "other") is None
        assert service.db_get_cached_analysis("other", next(iter(service._ANALYSIS_JOBS.values()))["fingerprint"]) is None
        decode.assert_called_once()


@pytest.mark.skipif(os.getenv("RUN_SCAN_MODELS") != "1", reason="Requires installed imaging checkpoints")
def test_auto_models_real_uploads(tmp_path, monkeypatch, auth_headers, grant_membership):
    import gzip
    from app.core import db
    from app.ml.models.hepatocare_v8 import model_status

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "scan.db")
    monkeypatch.setattr("app.api.access.get_supabase", lambda: None)
    db.init_db()
    db.db_create_user("user_alpha","alpha@example.org","","Test","alpha","1990-01-01")
    grant_membership("user_alpha")
    client = TestClient(app, headers=auth_headers)
    root = "/api/v1/uploads"

    def upload(files, mask=None):
        parts = [("files", f) for f in files]
        if mask:
            parts.append(("liver_mask", mask))
        response = client.post(root + "/analyze-async", files=parts)
        response.raise_for_status()
        job = response.json()
        deadline = time.monotonic() + 600
        while job["status"] in ("queued", "running"):
            assert time.monotonic() < deadline
            time.sleep(1)
            job = client.get(root + "/jobs/" + job["job_id"]).json()
        result = job["result"]
        assert result, job.get("error")
        saved = client.get(root + "/analysis/" + result["analysis_id"])
        assert saved.json() == result
        print(files[0][0], result["analysis_status"], result["model_name"], result["findings"], flush=True)
        return result

    gz = _make_nifti_bytes(spacing=(1.5, 1.5, 3))
    raw = gzip.decompress(gz)
    volumes = [("scan.nii", raw), ("scan.nii.gz", gz)]
    series = [(f"{i}.dcm", _make_dicom_slice(z_pos=3*i, instance_num=i+1)) for i in range(10)]
    scans = [upload([v]) for v in volumes]
    assert scans[0]["findings"] == scans[1]["findings"]
    for scan in [*scans, upload(series)]:
        assert "SwinUNETR" in scan["model_name"]
        assert scan["analysis_status"] == "INCONCLUSIVE"
        assert "estimated_liver_volume_ml" in scan["findings"]
    assert not upload(series[:1])["model_name"]
    ct = nib.Nifti1Image.from_bytes(raw)
    small = nib.Nifti1Image((ct.get_fdata() > -100).astype(np.uint8), ct.affine)
    rejected = upload([volumes[0]], ("mask.nii", small.to_bytes()))
    assert rejected["analysis_status"] == "INCONCLUSIVE"
    assert "lesion_score" not in rejected["findings"]
    gz = _make_nifti_bytes(spacing=(3, 3, 3))
    raw = gzip.decompress(gz)
    volumes = [("scan.nii", raw), ("scan.nii.gz", gz)]
    ct = nib.Nifti1Image.from_bytes(raw)
    mask = nib.Nifti1Image((ct.get_fdata() > -100).astype(np.uint8), ct.affine)
    assert model_status(verify_checksum=True)["checksum_verified"]
    outputs = [upload([v], ("mask.nii", mask.to_bytes())) for v in volumes]
    for result in outputs:
        assert "V8" in result["model_name"]
        assert result["analysis_status"] == "ANALYSIS_COMPLETED"
        assert 0 <= result["findings"]["lesion_score"] <= 1
    assert outputs[0]["findings"] == pytest.approx(outputs[1]["findings"])
