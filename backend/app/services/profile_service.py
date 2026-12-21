"""
Profile service: get and update user profile from Supabase
with in-memory fallback for local demo and offline testing.
"""

import logging
from typing import Optional
from datetime import date

from app.core.supabase_client import get_supabase
from app.core.db import db_get_profile, db_upsert_profile

logger = logging.getLogger(__name__)


def get_profile(user_id: str) -> Optional[dict]:
    """Fetch profile record for a user."""
    supabase = get_supabase()
    if supabase is None:
        return db_get_profile(user_id)

    try:
        response = (
            supabase.table("profiles")
            .select("*")
            .eq("id", user_id)
            .single()
            .execute()
        )
        return response.data or db_get_profile(user_id)
    except Exception as e:
        logger.error(f"Failed to fetch profile for {user_id}: {e}")
        return db_get_profile(user_id)


def update_profile(user_id: str, updates: dict) -> Optional[dict]:
    """
    Update profile fields for a user.
    updates: dict of fields to update (only non-None values).
    Returns updated profile dict.
    """
    payload = {k: v for k, v in updates.items() if v is not None}

    # Serialize date fields
    for k, v in payload.items():
        if isinstance(v, date):
            payload[k] = v.isoformat()

    supabase = get_supabase()
    if supabase is None:
        email = payload.get("email", "")
        return db_upsert_profile(user_id, email, payload)

    try:
        response = (
            supabase.table("profiles")
            .update(payload)
            .eq("id", user_id)
            .execute()
        )
        data = response.data
        if data:
            return data[0]
        return get_profile(user_id)
    except Exception as e:
        logger.error(f"Failed to update profile for {user_id}: {e}")
        email = payload.get("email", "")
        return db_upsert_profile(user_id, email, payload)


def upsert_profile(user_id: str, email: str, extra: Optional[dict] = None) -> Optional[dict]:
    """Create or update a profile row on registration."""
    payload = {"id": user_id, "email": email}
    if extra:
        payload.update(extra)

    supabase = get_supabase()
    if supabase is None:
        return db_upsert_profile(user_id, email, payload)

    try:
        response = supabase.table("profiles").upsert(payload).execute()
        data = response.data
        return data[0] if data else payload
    except Exception as e:
        logger.error(f"Failed to upsert profile for {user_id}: {e}")
        return db_upsert_profile(user_id, email, payload)
