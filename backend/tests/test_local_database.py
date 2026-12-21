from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from app.core import db
from app.main import app


def test_local_restart_and_isolation(grant_membership):
    account = dict(email="sqlite@example.org", password="TestOnly123!")
    with TestClient(app) as client:
        assert client.get("/health").json()["database"] == "sqlite"
        signup = client.post("/api/v1/auth/register", json={
            **account, "confirm_password": account["password"], "username": "sqlitetest",
            "date_of_birth": "1990-01-01", "full_name": "Test User",
        })
        signup.raise_for_status()
        grant_membership(signup.json()["id"])
        token = client.post("/api/v1/auth/login", json=account).json()["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"
        client.put("/api/v1/profile/me", json={"full_name": "Updated User"}).raise_for_status()
        buf = BytesIO()
        Image.new("RGB", (200, 200), (100, 150, 200)).save(buf, format="PNG")
        upload = client.post("/api/v1/uploads/medical-file", files={
            "file": ("ultrasound_liver.png", buf.getvalue(), "image/png")
        }).json()
        analysis = upload["analysis_id"]
        assert analysis and upload["file_id"]
        result = client.post("/api/v1/screening/predict", json={
            "age": 42, "gender": "Female", "bmi": 23.0, "alcohol_consumption": 0.5,
            "smoking": "Never", "genetic_risk": "Low", "physical_activity": 4.5,
            "diabetes": False, "hypertension": False, "liver_function_test": 19.5,
            "imaging_analysis_id": analysis,
        }).json()
        record = result["record_id"]

    with TestClient(app) as client:
        token = client.post("/api/v1/auth/login", json=account).json()["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"
        assert client.get("/api/v1/profile/me").json()["full_name"] == "Updated User"
        files = client.get("/api/v1/uploads/").json()
        assert files[0]["id"] == upload["file_id"] and files[0]["storage_path"] is None
        history = client.get("/api/v1/screening/history").json()
        assert history[0]["id"] == record
        assert history[0]["result"]["imaging_analysis"]["analysis_id"] == analysis
        assert client.get(f"/api/v1/uploads/analysis/{analysis}").status_code == 200
        assert client.post("/api/v1/auth/login", json={
            "email": "patient@hepatocare.ai", "password": "Password123",
        }).status_code == 401
        second = dict(email="another@example.org", password="TestOnly123!")
        client.post("/api/v1/auth/register", json={
            **second, "confirm_password": second["password"], "username": "seconduser",
            "date_of_birth": "1990-01-01", "full_name": "Second User",
        }).raise_for_status()
        other = client.post("/api/v1/auth/login", json=second).json()["access_token"]
        client.headers["Authorization"] = f"Bearer {other}"
        assert client.get("/api/v1/uploads/").json() == []
        assert client.get(f"/api/v1/screening/{record}").status_code == 404
        assert client.get(f"/api/v1/uploads/analysis/{analysis}").status_code == 404


def test_health_reports_unavailable_db(monkeypatch, tmp_path):
    with TestClient(app) as client:
        monkeypatch.setattr(db, "DB_PATH", tmp_path)
        assert client.get("/health").status_code == 503
