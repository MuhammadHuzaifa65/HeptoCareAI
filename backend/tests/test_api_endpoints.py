import io
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app
from app.core.security import create_access_token


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def auth_headers():
    token = create_access_token({"sub": "test_user_uuid_123", "email": "tester@hepatocare.ai"})
    return {"Authorization": f"Bearer {token}"}


def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "version" in data


def test_root_endpoint(client):
    response = client.get("/")
    assert response.status_code == 200
    # Root serves the compiled React application or API message
    assert "text/html" in response.headers.get("content-type", "") or "HepatoCare" in response.text


def test_screening_predict_endpoint(client, auth_headers):
    payload = {
        "age": 42,
        "gender": "Female",
        "bmi": 23.0,
        "alcohol_consumption": 0.5,
        "smoking": "Never",
        "genetic_risk": "Low",
        "physical_activity": 4.5,
        "diabetes": False,
        "hypertension": False,
        "liver_function_test": 19.5,
    }
    history_url = "/api/v1/screening/history"
    before = client.get(history_url, headers=auth_headers).json()
    preview = client.post("/api/v1/screening/preview", json=payload, headers=auth_headers)
    assert preview.status_code == 200
    assert preview.json()["record_id"] is None
    assert client.get(history_url, headers=auth_headers).json() == before
    response = client.post("/api/v1/screening/predict", json=payload, headers=auth_headers)
    assert preview.json()["result_label"] == response.json()["result_label"]
    assert response.status_code == 200
    data = response.json()
    assert "result_label" in data
    assert "disclaimer" in data
    assert "record_id" in data


def test_screening_history_endpoint(client, auth_headers):
    response = client.get("/api/v1/screening/history?page=1&page_size=5", headers=auth_headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_medical_upload_valid_image(client, auth_headers):
    img = Image.new("RGB", (200, 200), color=(100, 150, 200))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    file_bytes = buf.getvalue()

    files = {"file": ("ultrasound_liver.png", file_bytes, "image/png")}
    response = client.post("/api/v1/uploads/medical-file", files=files, headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["validation_status"] == "Valid Medical File"
    assert data["uploaded"] is True
    # 2D screenshots must NEVER run a synthetic classifier or return fake Normal Liver
    assert data["analysis_status"] == "NOT_ANALYZED"
    assert data["file_confidence"] is None


def test_medical_upload_liver_disease_pdf(client, auth_headers):
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "Laboratory report: Patient liver function test ALT 240 U/L, AST 210 U/L.\n"
        "Findings: Hepatomegaly with coarse echotexture consistent with liver cirrhosis.",
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    files = {"file": ("lab_report.pdf", pdf_bytes, "application/pdf")}
    response = client.post("/api/v1/uploads/medical-file", files=files, headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["validation_status"] == "Valid Medical File"
    assert data["uploaded"] is True
    assert data["analysis_status"] == "NOT_ANALYZED"
    assert data["extracted_alt"] == 240.0
    assert data["file_confidence"] is None


def test_medical_upload_unsupported_format(client, auth_headers):
    files = {"file": ("malware.exe", b"MZexecutable_bytes", "application/octet-stream")}
    response = client.post("/api/v1/uploads/medical-file", files=files, headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["validation_status"] == "Unsupported File Format"
    assert data["uploaded"] is False


def test_profile_get_and_update(client, auth_headers):
    # Get profile
    res_get = client.get("/api/v1/profile/me", headers=auth_headers)
    assert res_get.status_code == 200

    # Update profile
    update_payload = {"full_name": "Dr. Hepato Patient", "date_of_birth": "1985-05-20"}
    res_put = client.put("/api/v1/profile/me", json=update_payload, headers=auth_headers)
    assert res_put.status_code == 200
    updated = res_put.json()
    assert updated["full_name"] == "Dr. Hepato Patient"


def test_clinical_prediction_stays_separate_from_imaging_metadata(client, auth_headers):
    payload = {
        "age": 35,
        "gender": "Male",
        "bmi": 22.5,
        "alcohol_consumption": 0.0,
        "smoking": "Never",
        "genetic_risk": "Low",
        "physical_activity": 3.0,
        "diabetes": False,
        "hypertension": False,
        "liver_function_test": 20.0,
        "uploaded_file_name": "scan.nii.gz",
        "file_prediction": "Liver Disease",
        "file_confidence": 0.99,
    }
    pred_res = client.post("/api/v1/screening/predict", json=payload, headers=auth_headers)
    assert pred_res.status_code == 200
    # Clinical risk engine must remain strictly independent of imaging flags
    assert pred_res.json()["result_label"] == "Low Risk"
    assert pred_res.json()["file_prediction"] is None
    payload["imaging_analysis"] = {"analysis_status": "ANALYSIS_COMPLETED"}
    assert client.post("/api/v1/screening/predict", json=payload, headers=auth_headers).status_code == 422
    payload["imaging_analysis_id"] = "unavailable"
    assert client.post("/api/v1/screening/predict", json=payload, headers=auth_headers).status_code == 404
    from app.core.db import db_save_imaging_analysis
    from uuid import uuid4
    analysis_id = str(uuid4())
    db_save_imaging_analysis(analysis_id, "test_user_uuid_123", {
        "analysis_status": "INCONCLUSIVE", "uploaded_filename": "verified.nii",
    })
    payload["imaging_analysis_id"] = analysis_id
    saved = client.post("/api/v1/screening/predict", json=payload, headers=auth_headers)
    assert saved.status_code == 200
    assert saved.json()["imaging_analysis"]["analysis_status"] == "INCONCLUSIVE"
    assert saved.json()["uploaded_file_name"] == "verified.nii"


def test_chatbot_fallback_message(client, auth_headers):
    payload = {"message": "What is ALT liver enzyme?"}
    response = client.post("/api/v1/chatbot/message", json=payload, headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert "reply" in data
    assert "session_id" in data
