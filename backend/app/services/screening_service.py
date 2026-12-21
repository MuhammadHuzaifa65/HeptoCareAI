"""
Screening service: persist and retrieve prediction records in Supabase
with in-memory fallback for local demo and offline testing.
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from app.core.supabase_client import get_supabase
from app.schemas.screening import ScreeningInput, ScreeningResult
from app.core.db import (
    db_save_prediction,
    db_get_predictions,
    db_get_prediction_by_id,
)

logger = logging.getLogger(__name__)


def _normalize_record(r: dict) -> dict:
    """Ensure record has both input_data and inputs, and top-level result_label."""
    in_data = r.get("input_data") or r.get("inputs") or {}
    res_data = r.get("result") or {}
    lbl = r.get("result_label") or res_data.get("result_label", "")
    return {
        "id": r.get("id"),
        "user_id": r.get("user_id"),
        "input_data": in_data,
        "inputs": in_data,
        "result": res_data,
        "result_label": lbl,
        "model_version": r.get("model_version", "1.0.0"),
        "created_at": r.get("created_at"),
    }


def save_prediction(
    user_id: str,
    screening_input: ScreeningInput,
    result: ScreeningResult,
    model_version: str,
) -> Optional[str]:
    """
    Persist a screening result to prediction_records table.
    Returns the record UUID.
    """
    record_id = str(uuid.uuid4())
    input_data = {}
    for k, v in screening_input.model_dump().items():
        if hasattr(v, "value"):
            input_data[k] = v.value
        else:
            input_data[k] = v

    result_data = result.model_dump(exclude={"record_id"})

    supabase = get_supabase()
    if supabase is None:
        db_save_prediction(
            record_id=record_id,
            user_id=user_id,
            input_data=input_data,
            result=result_data,
            model_version=model_version,
        )
        logger.info(f"Saved prediction record {record_id} for user {user_id} in local SQLite database.")
        return record_id

    payload = {
        "id": record_id,
        "user_id": user_id,
        "input_data": input_data,
        "result": result_data,
        "model_version": model_version,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    try:
        supabase.table("prediction_records").insert(payload).execute()
        logger.info(f"Saved prediction record {record_id} for user {user_id} in Supabase.")
        return record_id
    except Exception as e:
        logger.error(f"Failed to save prediction to Supabase: {e} — falling back to local SQLite.")
        db_save_prediction(
            record_id=record_id,
            user_id=user_id,
            input_data=input_data,
            result=result_data,
            model_version=model_version,
        )
        return record_id


def get_history(user_id: str, page: int = 1, page_size: int = 10) -> list[dict]:
    """
    Fetch paginated screening history for a user.
    """
    supabase = get_supabase()
    if supabase is None:
        records = db_get_predictions(user_id=user_id, page=page, page_size=page_size)
        return [_normalize_record(r) for r in records]

    offset = (page - 1) * page_size
    try:
        response = (
            supabase.table("prediction_records")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .range(offset, offset + page_size - 1)
            .execute()
        )
        data = response.data or []
        return [_normalize_record(r) for r in data]
    except Exception as e:
        logger.error(f"Failed to fetch history from Supabase: {e}")
        records = db_get_predictions(user_id=user_id, page=page, page_size=page_size)
        return [_normalize_record(r) for r in records]


def get_record_by_id(record_id: str, user_id: str) -> Optional[dict]:
    """
    Fetch a specific record by ID with owner check.
    """
    supabase = get_supabase()
    if supabase is None:
        rec = db_get_prediction_by_id(record_id=record_id, user_id=user_id)
        return _normalize_record(rec) if rec else None

    try:
        response = (
            supabase.table("prediction_records")
            .select("*")
            .eq("id", record_id)
            .eq("user_id", user_id)
            .single()
            .execute()
        )
        if response.data:
            return _normalize_record(response.data)
        return None
    except Exception as e:
        logger.error(f"Failed to fetch record {record_id} from Supabase: {e}")
        rec = db_get_prediction_by_id(record_id=record_id, user_id=user_id)
        return _normalize_record(rec) if rec else None
