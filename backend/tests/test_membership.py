from datetime import datetime
from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
from app.api.billing import bootstrap_admin_from_env, next_month
from app.core import db
from app.main import app
from manage_admin import configure


def test_membership_review():
    configure("testoperator", "private-test-passphrase")
    client = TestClient(app, base_url="http://testserver/api/v1/")
    login = {"email": "member@example.org", "password": "TestOnly123"}
    uid = client.post("auth/register", json={**login, "confirm_password": login["password"],
        "full_name":"Test Member","username":"member","date_of_birth":"1990-01-01"}).json()["id"]
    def bearer(token):
        return {"Authorization":"Bearer "+token}
    member = bearer(client.post("auth/login", json=login).json()["access_token"])
    assert client.get("admin/overview", headers=member).status_code == 401
    admin = bearer(client.post("admin/login", json={"username":"testoperator","password":"private-test-passphrase"}).json()["token"])
    assert client.put("admin/plan", headers=admin, json={"amount":"123.50","currency":"PKR","instructions":"Test only"}).is_success
    def status():
        return client.get("membership", headers=member).json()
    assert not status()["active"]
    assert client.post("screening/predict", headers=member, json={}).status_code == 402
    assert client.post("uploads/analyze-async", headers=member, files={"files":("x.nii",b"abc")}).status_code == 402
    buf = BytesIO()
    Image.new("RGB",(200,100),"green").save(buf,"PNG")
    def upload(data):
        return client.post("membership/receipt",headers=member,files={"file":("test.png",data)},
                           data={"revision":status()["plan"]["revision"],"reference":"tx-123"})
    assert upload(b"not valid").status_code == 415
    assert upload(buf.getvalue()).status_code == 201
    assert upload(buf.getvalue()).status_code == 409
    pid = status()["payments"][0]["id"]
    assert client.get("admin/receipts/"+pid,headers=member).status_code == 401
    assert client.get("admin/receipts/"+pid,headers=admin).headers["content-type"] == "image/jpeg"
    assert client.post(f"admin/payments/{pid}/reject",headers=admin).is_success
    assert not status()["active"]
    assert upload(buf.getvalue()).status_code == 201
    pid = status()["payments"][0]["id"]
    for code in [200,409]:
        assert client.post(f"admin/payments/{pid}/approve",headers=admin).status_code == code
    assert status()["active"]
    assert upload(buf.getvalue()).status_code == 409
    assert "password" not in client.get("admin/overview",headers=admin).text
    assert client.get("admin/users/"+uid,headers=admin).is_success
    with db.get_connection() as conn:
        conn.execute("UPDATE users SET paid_until='2000-01-01' WHERE id=?", (uid,))
    assert not status()["active"]
    for flag,code in [(True,403),(False,401)]:
        assert client.put("admin/users/"+uid,headers=admin,json={"blocked":flag}).is_success
        assert client.get("profile/me",headers=member).status_code == code
        assert client.post("auth/login",json=login).status_code == (403 if flag else 200)
    client.post("admin/logout",headers=admin)
    assert client.get("admin/overview",headers=admin).status_code == 401
    assert next_month(datetime(2028,1,31)) == datetime(2028,2,29)


def test_bootstrap_admin_from_env():
    assert bootstrap_admin_from_env(None, None) is False
    assert bootstrap_admin_from_env("railwayadmin", "Railway-Strong-Passphrase-2026!") is True
    client = TestClient(app, base_url="http://testserver/api/v1/")
    res = client.post(
        "admin/login",
        json={"username": "railwayadmin", "password": "Railway-Strong-Passphrase-2026!"},
    )
    assert res.status_code == 200
    token = res.json()["token"]
    # Calling bootstrap again with identical credentials preserves the active session
    assert bootstrap_admin_from_env("railwayadmin", "Railway-Strong-Passphrase-2026!") is True
    assert client.get("admin/overview", headers={"Authorization": f"Bearer {token}"}).status_code == 200
