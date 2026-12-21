from datetime import datetime
from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
from app.api.billing import next_month
from app.core import db
from app.main import app
from manage_admin import configure


def test_membership_review():
    configure("testoperator", "private-test-passphrase")
    client = TestClient(app, base_url="http://testserver/api/v1/")
    login = {"email": "member@example.org", "password": "TestOnly123!"}
    uid = client.post("auth/register", json={**login, "confirm_password": login["password"],
        "full_name":"Test Member","username":"member","date_of_birth":"1990-01-01"}).json()["id"]
    def bearer(token):
        return {"Authorization":"Bearer "+token}
    member = bearer(client.post("auth/login", json=login).json()["access_token"])
    assert not client.get("membership", headers=member).json()["active"]
    assert client.post("screening/predict", headers=member, json={}).status_code == 402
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
    second = dict(email="second@example.org", password=login["password"])
    signup = {**second, "confirm_password":second["password"], "full_name":"Test Member",
              "username":"MEMBER","date_of_birth":"1990-01-01"}
    assert client.post("auth/register", json=signup).status_code == 409
    signup["username"]="member2"
    second_id=client.post("auth/register", json=signup).json()["id"]
    other=bearer(client.post("auth/login", json=second).json()["access_token"])
    assert client.put("profile/me",headers=other,json={"username":"Member"}).status_code == 409
    assert client.put("profile/me",headers=other,json={"username":"newmember"}).is_success
    assert db.db_get_user_by_id(second_id)["username"] == "newmember"
    assert client.get("membership",headers=other).json()["payments"] == []
    with db.get_connection() as conn:
        conn.execute("UPDATE users SET paid_until='2099-01-01' WHERE id=?", (second_id,))
    assert not client.get("membership",headers=other).json()["active"]
    for route in ["screening/predict","screening/preview","chatbot/message","whatif/"]:
        assert client.post(route,headers=other,json={}).status_code == 402
    assert client.post("uploads/analyze-async",headers=other,files={"files":("x.nii",b"abc")}).status_code == 402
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
