import asyncio
import io

import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient

from app.api import uploads
from app.core.security import create_access_token
from app.main import app


def test_nifti_limit_inclusive_and_scoped():
    limit = 300 * 1024**2
    for name in ("scan.nii", "SCAN.NII.GZ"):
        file = UploadFile(io.BytesIO(b"test"), filename=name, size=limit)
        assert uploads._upload_limit([file], uploads.MAX_BYTES) == limit
        assert asyncio.run(uploads._read_checked_files([file], uploads.MAX_SERIES_BYTES)) == [(name, b"test")]
        file.size += 1
        with pytest.raises(HTTPException) as exc:
            asyncio.run(uploads._read_checked_files([file], uploads.MAX_SERIES_BYTES))
        assert exc.value.status_code == 413
    for name in ("report.pdf", "scan.nii.exe", "scan.dcm"):
        assert uploads._upload_limit([UploadFile(io.BytesIO(), filename=name)], 123) == 123


@pytest.mark.parametrize("route,field", [
    ("medical-file", "file"), ("nifti", "file"), ("validate", "files"),
    ("analyze", "files"), ("analyze-async", "files"),
])
def test_all_nifti_routes_enforce_limit(monkeypatch, route, field):
    monkeypatch.setattr(uploads, "MAX_NIFTI_BYTES", 1024)
    token = create_access_token({"sub": "user_alpha"})
    client = TestClient(app, headers={"Authorization": "Bearer " + token})
    response = client.post("/api/v1/uploads/" + route, files={field: ("scan.nii.gz", bytes(1025))})
    assert response.status_code == 413


def test_size_checked_even_without_content_length(monkeypatch):
    monkeypatch.setattr(uploads, "MAX_NIFTI_BYTES", 16)
    file = UploadFile(io.BytesIO(bytes(17)), filename="scan.nii")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(uploads._read_checked_files([file], uploads.MAX_BYTES))
    assert exc.value.status_code == 413
