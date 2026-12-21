"""SQLite monthly memberships with private receipts and manual reconciliation."""
import calendar
import hashlib
import io
import json
import secrets
import sqlite3
import time
import uuid
from contextlib import closing
from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from fastapi.security import HTTPBearer
from passlib.hash import pbkdf2_sha256
from PIL import Image, ImageOps
from pydantic import BaseModel, Field, SecretStr

from app.api.access import get_current_user_id, now
from app.core.db import get_connection
from app.core.security import verify_password
from app.core.supabase_client import get_supabase

router = APIRouter()
PAYMENT_FIELDS = "p.id,p.user_id,p.amount,p.currency,p.reference,p.status,p.created_at,p.reviewed_at,p.expires"


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def configure_admin(username: str, password: str) -> None:
    clean_user = username.strip()
    if len(clean_user) < 4 or len(password) < 15 or clean_user == password:
        raise ValueError("Use a username of 4+ characters and a distinct password of 15+ characters.")
    hasher = pbkdf2_sha256.using(rounds=600000)
    with closing(get_connection()) as db, db:
        db.execute(
            "INSERT OR REPLACE INTO administrator(id,login_hash,password_hash) VALUES(1,?,?)",
            (hasher.hash(clean_user), hasher.hash(password)),
        )


def bootstrap_admin_from_env(username: str | None, password: str | None) -> bool:
    if not username or not password:
        return False
    clean_user = username.strip()
    with closing(get_connection()) as db:
        row = db.execute("SELECT login_hash, password_hash FROM administrator WHERE id=1").fetchone()
    if row and verify_password(clean_user, row["login_hash"]) and verify_password(password, row["password_hash"]):
        return True
    configure_admin(clean_user, password)
    return True


def admin_session(auth=Depends(HTTPBearer(auto_error=False))):
    with closing(get_connection()) as db:
        if not auth or not db.execute("SELECT 1 FROM administrator WHERE session_hash=? AND expires>?",
                                      (digest(auth.credentials), time.time())).fetchone():
            raise HTTPException(401, "Administrator sign-in required.")


class Login(BaseModel):
    username: SecretStr
    password: SecretStr


@router.post("/admin/login")
def login(body: Login):
    token = secrets.token_urlsafe(40)
    with closing(get_connection()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM administrator").fetchone()
        if not row:
            raise HTTPException(
                403,
                "Administrator not configured. Set ADMIN_USERNAME and ADMIN_PASSWORD (15+ chars) in server environment variables, or run manage_admin.py on the server.",
            )
        if row["locked_until"] > time.time():
            raise HTTPException(429, "Too many attempts. Try again in 5 minutes.")
        name_ok = verify_password(body.username.get_secret_value().strip(), row["login_hash"])
        password_ok = verify_password(body.password.get_secret_value(), row["password_hash"])
        if name_ok and password_ok:
            db.execute("UPDATE administrator SET session_hash=?,expires=?,attempts=0,locked_until=0",
                       (digest(token), time.time()+1800))
            return {"token": token}
        failures = row["attempts"] + 1
        db.execute("UPDATE administrator SET attempts=?,locked_until=?",
                   (failures % 5, time.time()+300 if failures >= 5 else 0))
    raise HTTPException(401, "Invalid administrator credentials.")


admin = APIRouter(prefix="/admin", dependencies=[Depends(admin_session)])


@admin.post("/logout")
def logout():
    with closing(get_connection()) as db, db:
        db.execute("UPDATE administrator SET session_hash=NULL")


class Plan(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    currency: str = Field(pattern="^[A-Z]{3}$")
    instructions: str = Field(min_length=4, max_length=1000)


@admin.put("/plan")
def set_plan(plan: Plan):
    if get_supabase() or len(plan.instructions.strip()) < 4:
        raise HTTPException(400, "Use SQLite and enter transfer instructions.")
    with closing(get_connection()) as db, db:
        db.execute("INSERT OR REPLACE INTO monthly_plan VALUES(1,?,?,?,?)",
                   (format(plan.amount, ".2f"), plan.currency, plan.instructions.strip(), str(uuid.uuid4())))


def current_plan(db):
    row = db.execute("SELECT * FROM monthly_plan").fetchone()
    return dict(row) if row else None


@router.get("/membership")
def membership(uid: str = Depends(get_current_user_id)):
    with closing(get_connection()) as db:
        plan = current_plan(db)
        row = db.execute("SELECT paid_until FROM users WHERE id=?", (uid,)).fetchone()
        expiry = row[0] if row else None
        history = db.execute(f"SELECT {PAYMENT_FIELDS} FROM payments p WHERE user_id=? ORDER BY created_at DESC", (uid,))
        return {"plan": plan, "expires": expiry, "active": not plan or (expiry or "") > now().isoformat(),
                "payments": [dict(p) for p in history]}


def receipt_bytes(file):
    data = file.read(5 * 1024**2 + 1)
    if len(data) > 5 * 1024**2:
        raise HTTPException(413, "Receipt must be at most 5 MB.")
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG"]) as image:
            if image.width * image.height > 12000000 or getattr(image, "is_animated", False):
                raise ValueError()
            clean = ImageOps.exif_transpose(image).convert("RGB")
            clean.thumbnail((2200, 2200))
            output = io.BytesIO()
            clean.save(output, "JPEG", quality=90)
            return output.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(415, "Upload a valid PNG or JPEG up to 12 megapixels.")


@router.post("/membership/receipt", status_code=201)
def submit(file: UploadFile, revision: str = Form(), reference: str = Form(min_length=3, max_length=80),
           uid: str = Depends(get_current_user_id)):
    reference = "".join(reference.upper().split())
    if len(reference) < 3:
        raise HTTPException(400, "Enter the transfer reference.")
    image = receipt_bytes(file.file)
    with closing(get_connection()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        plan = current_plan(db)
        if not plan or plan["revision"] != revision:
            raise HTTPException(409, "Refresh to check current payment details.")
        try:
            db.execute("""INSERT INTO payments(id,user_id,amount,currency,reference,receipt,digest,created_at)
                       VALUES(?,?,?,?,?,?,?,?)""", (str(uuid.uuid4()), uid, plan["amount"], plan["currency"],
                       reference, image, hashlib.sha256(image).hexdigest(), now().isoformat()))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Already submitted or another payment is awaiting review.")


@admin.get("/overview")
def overview():
    with closing(get_connection()) as db:
        users = db.execute("""SELECT u.id,u.email,u.created_at,u.blocked,u.paid_until,
            p.full_name,p.username,p.date_of_birth,p.updated_at,
            (SELECT COUNT(*) FROM imaging_analyses WHERE user_id=u.id AND analysis_status='ANALYSIS_COMPLETED') scans,
            (SELECT COUNT(*) FROM prediction_records WHERE user_id=u.id) screenings,
            (SELECT COUNT(*) FROM medical_files WHERE user_id=u.id) uploads
            FROM users u LEFT JOIN profiles p ON p.id=u.id WHERE u.id!='demo_patient_uuid_001'
            ORDER BY u.created_at DESC""").fetchall()
        payments = db.execute(f"""SELECT {PAYMENT_FIELDS},u.email FROM payments p JOIN users u ON u.id=p.user_id
                               ORDER BY p.status='pending' DESC,p.created_at DESC""")
        return {"plan": current_plan(db), "users": [dict(u) for u in users], "payments": [dict(p) for p in payments]}


@admin.get("/users/{uid}")
def records(uid: str):
    with closing(get_connection()) as db:
        result = {}
        for table in ("prediction_records", "imaging_analyses", "medical_files"):
            rows = db.execute(f"SELECT * FROM {table} WHERE user_id=? ORDER BY created_at DESC", (uid,))
            result[table] = [{k: json.loads(v) if k in ("payload", "input_data", "result") else v
                              for k, v in dict(row).items()} for row in rows]
        return result


class Block(BaseModel):
    blocked: bool


@admin.put("/users/{uid}")
def block(uid: str, body: Block):
    with closing(get_connection()) as db, db:
        if uid == "demo_patient_uuid_001" or not db.execute(
            "UPDATE users SET blocked=?,session_version=session_version+1 WHERE id=?", (body.blocked, uid)
        ).rowcount:
            raise HTTPException(404, "Unknown user.")


@admin.get("/receipts/{pid}")
def receipt(pid: str):
    with closing(get_connection()) as db:
        row = db.execute("SELECT receipt FROM payments WHERE id=?", (pid,)).fetchone()
        if not row:
            raise HTTPException(404, "Receipt unavailable.")
        return Response(row[0], media_type="image/jpeg", headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})


def next_month(start):
    year, month = start.year + (start.month == 12), start.month % 12 + 1
    return start.replace(year=year, month=month, day=min(start.day, calendar.monthrange(year, month)[1]))


@admin.post("/payments/{pid}/{decision}")
def review(pid: str, decision: Literal["approve", "reject"]):
    with closing(get_connection()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT p.user_id,u.paid_until,u.blocked FROM payments p JOIN users u
                         ON p.user_id=u.id WHERE p.id=? AND p.status='pending'""", (pid,)).fetchone()
        if not row:
            raise HTTPException(409, "Payment missing or already reviewed.")
        stamp = now()
        expiry = None
        if decision == "approve":
            if row["blocked"]:
                raise HTTPException(409, "Unblock this account before approving.")
            start = max(stamp, datetime.fromisoformat(row["paid_until"])) if row["paid_until"] else stamp
            expiry = next_month(start).isoformat()
            db.execute("UPDATE users SET paid_until=? WHERE id=?", (expiry, row["user_id"]))
        db.execute("UPDATE payments SET status=?,reviewed_at=?,expires=? WHERE id=?",
                   ("approved" if expiry else "rejected", stamp.isoformat(), expiry, pid))


router.include_router(admin)
