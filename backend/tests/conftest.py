"""Keep the test suite separate from real user records and hosted services."""
import pytest

from app.core import db
from app.core.config import settings


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_MODE", "sqlite")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    for uid in ("test_user_uuid_123", "image_test", "different_user", "user_alpha", "user_beta"):
        db.db_create_user(uid, uid+"@example.org", "", "Test", uid, "1990-01-01")
