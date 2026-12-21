import asyncio
from collections import OrderedDict
import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr

from app.core.config import settings
from app.core.security import create_access_token
from app.main import app


@pytest.mark.parametrize("scenario", ["approved", "local", "unavailable", "timeout", "invalid", "cached"])
def test_ordinary_image_upload(monkeypatch, scenario):
    monkeypatch.setattr("app.services.image_description._descriptions", OrderedDict())
    monkeypatch.setattr(settings, "GEMINI_API_KEY", SecretStr("test-only-key"))
    if scenario == "timeout":
        monkeypatch.setattr(settings, "GEMINI_IMAGE_TIMEOUT_SECONDS", 0.02)
    calls = []

    async def respond(request):
        calls.append(request)
        assert request.headers["x-goog-api-key"] == "test-only-key"
        assert request.url.host == "generativelanguage.googleapis.com"
        payload = json.loads(request.read())
        assert request.url.path.endswith(":generateContent")
        assert payload["contents"][0]["parts"][1]["inlineData"]["mimeType"] == "image/jpeg"
        assert "example.png" not in str(payload)
        if scenario == "unavailable":
            return httpx.Response(503)
        if scenario == "timeout":
            await asyncio.sleep(1)
        return httpx.Response(200, json={
            "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": "A blue square."}]}},
            ],
        })

    original_client = httpx.AsyncClient
    monkeypatch.setattr("app.services.image_description.httpx.AsyncClient",
                        lambda **kwargs: original_client(transport=httpx.MockTransport(respond), **kwargs))
    credentials = {"Authorization": "Bearer " + create_access_token({"sub": "image_test"})}
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), "blue").save(buf, format="PNG")
    data = b"invalid" if scenario == "invalid" else buf.getvalue()
    client = TestClient(app)

    def upload(headers):
        return client.post(
            "/api/v1/uploads/describe-image", headers=headers,
            data={"allow_gemini": str(scenario != "local").lower()},
            files={"file": ("example.png", data, "image/png")},
        )
    result = upload(credentials)
    if scenario == "invalid":
        assert result.status_code == 415
    else:
        result.raise_for_status()
        body = result.json()
        assert body["width"] == body["height"] == 32
        assert body["source"] == ("gemini" if scenario in ("approved", "cached") else "local")
        if scenario in ("approved", "cached"):
            assert body["description"] == "A blue square."
    if scenario == "cached":
        assert upload(credentials).json() == body
        assert len(calls) == 1
        other = {"Authorization": "Bearer " + create_access_token({"sub": "different_user"})}
        assert upload(other).json() == body
        assert len(calls) == 2
    else:
        assert len(calls) == int(scenario in ("approved", "unavailable", "timeout"))
