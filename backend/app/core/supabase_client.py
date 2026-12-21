import logging
import re
from typing import Optional, Any
from app.core.config import settings

logger = logging.getLogger(__name__)
_VALID_SUPABASE_URL_RE = re.compile(r"^https://[a-z0-9-]+\.supabase\.co/?$", re.IGNORECASE)

_client: Optional[Any] = None


def get_supabase() -> Optional[Any]:
    global _client
    if settings.DATABASE_MODE == "sqlite":
        return None
    if _client is None:
        url = (settings.SUPABASE_URL or "").strip()
        if not url or not settings.SUPABASE_SERVICE_ROLE_KEY or not _VALID_SUPABASE_URL_RE.match(url):
            logger.info("Valid Supabase API URL/credentials not configured. Using local SQLite store.")
            return None
        try:
            from supabase import create_client
            _client = create_client(url, settings.SUPABASE_SERVICE_ROLE_KEY)
        except Exception as e:
            logger.error(f"Failed to initialize Supabase client: {e}")
            return None
    return _client
