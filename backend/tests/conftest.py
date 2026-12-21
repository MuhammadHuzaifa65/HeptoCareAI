"""Keep the test suite separate from real user records and hosted services."""
import pytest

from app.core import db
from app.core.config import settings


@pytest.fixture
def grant_membership():
    def grant(uid):
        expiry = "2099-01-01T00:00:00+00:00"
        with db.get_connection() as conn:
            conn.execute("UPDATE users SET paid_until=? WHERE id=?", (expiry, uid))
            conn.execute("""INSERT INTO payments(id,user_id,amount,currency,reference,receipt,digest,status,created_at,expires)
                         VALUES(?,?,'1','PKR',?,X'00',?,'approved','2020-01-01',?)""", (uid,uid,uid,uid,expiry))
    return grant


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch, grant_membership):
    monkeypatch.setattr(settings, "DATABASE_MODE", "sqlite")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    for uid in ("test_user_uuid_123", "image_test", "different_user", "user_alpha", "user_beta"):
        db.db_create_user(uid, uid+"@example.org", "", "Test", uid, "1990-01-01")
        grant_membership(uid)
