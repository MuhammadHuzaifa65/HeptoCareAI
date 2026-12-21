"""
Supabase Storage integration for HepatoCare AI medical files.
Bucket: 'medical-files' (private)
"""

import logging
import uuid
from typing import Optional

from app.core.supabase_client import get_supabase

logger = logging.getLogger(__name__)

BUCKET_NAME = "medical-files"


def upload_file(
    data: bytes,
    filename: str,
    content_type: str,
    user_id: str,
) -> Optional[str]:
    """
    Upload file to Supabase storage.
    Returns the storage path on success, None on failure.
    """
    supabase = get_supabase()
    if supabase is None:
        logger.warning("Supabase unavailable — file not uploaded to storage.")
        return None

    safe_name = f"{user_id}/{uuid.uuid4().hex}_{filename}"
    try:
        response = supabase.storage.from_(BUCKET_NAME).upload(
            path=safe_name,
            file=data,
            file_options={"content-type": content_type, "upsert": "false"},
        )
        logger.info(f"Uploaded file to storage: {safe_name}")
        return safe_name
    except Exception as e:
        logger.error(f"Storage upload failed: {e}")
        return None


def get_signed_url(storage_path: str, expires_in: int = 3600) -> Optional[str]:
    """
    Generate a signed URL for a private file.
    Returns URL string or None on failure.
    """
    supabase = get_supabase()
    if supabase is None:
        return None
    try:
        response = supabase.storage.from_(BUCKET_NAME).create_signed_url(
            path=storage_path,
            expires_in=expires_in,
        )
        return response.get("signedURL") or response.get("signedUrl")
    except Exception as e:
        logger.error(f"Failed to generate signed URL for {storage_path}: {e}")
        return None


def delete_file(storage_path: str) -> bool:
    """
    Delete a file from Supabase storage.
    Returns True on success, False on failure.
    """
    supabase = get_supabase()
    if supabase is None:
        return False
    try:
        supabase.storage.from_(BUCKET_NAME).remove([storage_path])
        logger.info(f"Deleted file from storage: {storage_path}")
        return True
    except Exception as e:
        logger.error(f"Storage delete failed for {storage_path}: {e}")
        return False
