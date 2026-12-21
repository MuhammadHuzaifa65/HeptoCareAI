"""
Auth API router for HepatoCare AI.
Provides full Supabase authentication when configured,
with complete in-memory local authentication fallback for standalone local execution.
"""

import logging
import uuid
import sqlite3
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, status, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from app.schemas.auth import (
    RegisterRequest,
    LoginRequest,
    TokenResponse,
    ResetPasswordRequest,
    UserResponse,
)
from app.core.supabase_client import get_supabase
from app.core.security import (
    get_password_hash,
    verify_password,
    create_access_token,
)
from app.core.db import (
    db_get_user_by_email,
    db_get_user_by_id,
    db_create_user,
    db_get_profile,
    db_upsert_profile,
)
from app.services.profile_service import upsert_profile, get_profile
from app.core.config import settings

from app.api.access import get_current_user_id

logger = logging.getLogger(__name__)
router = APIRouter()
bearer_scheme = HTTPBearer(auto_error=False)


@router.post("/register", response_model=UserResponse, status_code=201)
async def register(body: RegisterRequest):
    supabase = get_supabase()

    # Mode 1: Supabase configured
    if supabase is not None:
        try:
            auth_resp = supabase.auth.sign_up(
                {
                    "email": body.email,
                    "password": body.password,
                    "options": {
                        "data": {
                            "full_name": body.full_name,
                            "username": body.username,
                        }
                    },
                }
            )
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

        if auth_resp.user is None:
            raise HTTPException(status_code=400, detail="Registration failed. Email may already be in use.")

        user = auth_resp.user
        upsert_profile(
            user_id=user.id,
            email=user.email,
            extra={
                "full_name": body.full_name,
                "username": body.username,
                "date_of_birth": body.date_of_birth.isoformat(),
            },
        )
        return UserResponse(
            id=user.id,
            email=user.email,
            full_name=body.full_name,
            username=body.username,
            date_of_birth=body.date_of_birth,
            created_at=str(user.created_at),
        )

    # Mode 2: Standalone local execution with persistent SQLite database
    norm_email = body.email.lower().strip()
    existing_user = db_get_user_by_email(norm_email)
    if existing_user is not None:
        raise HTTPException(status_code=400, detail="Registration failed. Email is already registered.")

    user_id = str(uuid.uuid4())
    pw_hash = get_password_hash(body.password)
    try:
        user_record = db_create_user(
            user_id, norm_email, pw_hash, body.full_name, body.username, body.date_of_birth.isoformat(),
        )
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Email or username already taken.")

    return UserResponse(
        id=user_id,
        email=norm_email,
        full_name=body.full_name,
        username=body.username,
        date_of_birth=body.date_of_birth,
        created_at=user_record["created_at"],
    )


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest):
    supabase = get_supabase()

    # Mode 1: Supabase configured
    if supabase is not None:
        try:
            auth_resp = supabase.auth.sign_in_with_password(
                {"email": body.email, "password": body.password}
            )
        except Exception:
            raise HTTPException(status_code=401, detail="Invalid email or password")

        if auth_resp.session is None:
            raise HTTPException(status_code=401, detail="Invalid email or password")

        return TokenResponse(
            access_token=auth_resp.session.access_token,
            token_type="bearer",
            user_id=auth_resp.user.id,
            email=auth_resp.user.email,
        )

    # Mode 2: Standalone local execution with persistent SQLite database
    norm_email = body.email.lower().strip()
    user_record = db_get_user_by_email(norm_email)
    if not user_record or not user_record["password_hash"]:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if not verify_password(body.password, user_record["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if user_record["blocked"]:
        raise HTTPException(403, "Account blocked. Contact the administrator.")
    token = create_access_token(
        data={"version": user_record["session_version"], "sub": user_record["id"], "email": user_record["email"]}
    )

    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user_id=user_record["id"],
        email=user_record["email"],
    )


@router.post("/logout", status_code=204)
async def logout(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)):
    supabase = get_supabase()
    if supabase is not None and credentials is not None:
        try:
            supabase.auth.sign_out()
        except Exception:
            pass
    return None


@router.get("/me", response_model=UserResponse)
async def get_me(user_id: str = Depends(get_current_user_id)):
    supabase = get_supabase()

    if supabase is not None:
        try:
            profile_resp = (
                supabase.table("profiles")
                .select("*")
                .eq("id", user_id)
                .single()
                .execute()
            )
            profile = profile_resp.data or {}
        except Exception:
            profile = {}

        email = profile.get("email", "")
        return UserResponse(
            id=user_id,
            email=email,
            username=profile.get("username"),
            full_name=profile.get("full_name"),
            date_of_birth=profile.get("date_of_birth"),
            created_at=profile.get("created_at"),
        )

    # Local mode SQLite lookup
    local_user = db_get_user_by_id(user_id) or db_get_profile(user_id) or {}
    return UserResponse(
        id=user_id,
        email=local_user.get("email", ""),
        username=local_user.get("username", "patient"),
        full_name=local_user.get("full_name", ""),
        date_of_birth=local_user.get("date_of_birth"),
        created_at=local_user.get("created_at"),
    )


@router.post("/reset-password")
async def reset_password(body: ResetPasswordRequest):
    supabase = get_supabase()
    if supabase is not None:
        try:
            supabase.auth.reset_password_email(body.email)
        except Exception as e:
            logger.warning(f"Password reset request failed: {e}")

    # Always return 200 to prevent user enumeration
    return {"message": "If that email is registered, a reset link has been sent."}


@router.get("/google/url")
async def google_oauth_url():
    supabase = get_supabase()
    if supabase is not None:
        try:
            response = supabase.auth.sign_in_with_oauth(
                {
                    "provider": "google",
                    "options": {"redirect_to": f"{settings.FRONTEND_URL}/auth/callback"},
                }
            )
            return {"url": response.url, "configured": True}
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to generate OAuth URL: {e}")

    return {
        "url": f"{settings.FRONTEND_URL}/dashboard",
        "configured": False,
        "message": "Google OAuth requires Supabase configuration. In local mode, you can use email/password.",
    }
