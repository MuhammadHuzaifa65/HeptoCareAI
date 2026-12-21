from datetime import datetime, timezone
from contextlib import closing
from fastapi import HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.core.db import db_get_user_by_id, get_connection
from app.core.security import decode_token
from app.core.supabase_client import get_supabase


def now():
    return datetime.now(timezone.utc)


def get_current_user_id(credentials: HTTPAuthorizationCredentials = Depends(HTTPBearer(auto_error=False))) -> str:
    if not credentials:
        raise HTTPException(401, "Sign in to continue.")
    token = credentials.credentials
    supabase = get_supabase()
    if supabase is not None:
        try:
            return supabase.auth.get_user(token).user.id
        except Exception:
            raise HTTPException(401, "Invalid or expired login.")
    claims = decode_token(token) or {}
    user = db_get_user_by_id(claims.get("sub", ""))
    if user and user["blocked"]:
        raise HTTPException(403, "Account blocked. Contact the administrator.")
    if not user or claims.get("version", 0) != user["session_version"]:
        raise HTTPException(401, "Sign in again.")
    return user["id"]


def membership_access(db, user_id: str):
    # The immutable account ID owns the receipt. Never match by display name.
    account = db.execute("""
        SELECT u.email, u.username, u.paid_until,
               EXISTS(SELECT 1 FROM payments p WHERE p.user_id=u.id
                      AND p.status='approved' AND p.expires=u.paid_until
                      AND julianday(p.expires)>julianday(?)) AS active
        FROM users u JOIN profiles f ON f.id=u.id
          AND lower(f.email)=lower(u.email) AND lower(f.username)=lower(u.username)
        WHERE u.id=? AND u.blocked=0
    """, (now().isoformat(), user_id)).fetchone()
    if not account:
        raise HTTPException(403, "Unable to verify the account email and username. Contact the administrator.")
    return account


def require_subscription(user_id: str = Depends(get_current_user_id)):
    with closing(get_connection()) as db:
        if not membership_access(db, user_id)["active"]:
            raise HTTPException(402, "A current monthly membership is required. Open Payments.")
