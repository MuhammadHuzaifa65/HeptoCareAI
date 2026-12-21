"""
Profile API router.
GET  /me      — fetch current user profile
PUT  /me      — update profile fields
"""

import logging
import sqlite3
from fastapi import APIRouter, HTTPException, Depends

from app.schemas.profile import ProfileUpdate, ProfileResponse
from app.services.profile_service import get_profile, update_profile

from app.api.access import get_current_user_id

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/me", response_model=ProfileResponse)
async def get_my_profile(user_id: str = Depends(get_current_user_id)):
    profile = get_profile(user_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Profile not found")
    return ProfileResponse(**profile)


@router.put("/me", response_model=ProfileResponse)
async def update_my_profile(
    body: ProfileUpdate,
    user_id: str = Depends(get_current_user_id),
):
    updates = body.model_dump(exclude_none=True)
    try:
        updated = update_profile(user_id=user_id, updates=updates)
    except sqlite3.IntegrityError:
        raise HTTPException(409, "That username is already taken.")
    if updated is None:
        raise HTTPException(status_code=503, detail="Could not update profile")
    return ProfileResponse(**updated)
