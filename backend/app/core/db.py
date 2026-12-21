"""
Local SQLite database engine for HepatoCare AI.
Provides permanent on-disk persistence for users, profiles, and prediction records
when running on a local server without Supabase.
"""

import json
import os
import sqlite3
import logging
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional, Any



logger = logging.getLogger(__name__)


def _resolve_db_path() -> Path:
    explicit = os.environ.get("HEPATOCARE_DB_PATH", "").strip()
    if explicit:
        return Path(explicit)
    data_dir = os.environ.get("DATA_DIR", "").strip()
    if data_dir:
        return Path(data_dir) / "hepatocare_local.db"
    return Path(__file__).parent.parent.parent / "hepatocare_local.db"


DB_PATH = _resolve_db_path()


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Initialize database tables."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT,
            username TEXT UNIQUE,
            date_of_birth TEXT,
            created_at TEXT NOT NULL
        );
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS profiles (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL,
            full_name TEXT,
            username TEXT,
            date_of_birth TEXT,
            updated_at TEXT NOT NULL
        );
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS prediction_records (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            input_data TEXT NOT NULL,
            result TEXT NOT NULL,
            result_label TEXT,
            model_version TEXT,
            created_at TEXT NOT NULL
        );
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS imaging_analyses (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            analysis_status TEXT NOT NULL,
            uploaded_filename TEXT NOT NULL,
            imaging_modality TEXT,
            scan_format TEXT,
            detected_disease_task TEXT,
            payload TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS imaging_result_cache (
            user_id TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            analysis_id TEXT NOT NULL,
            PRIMARY KEY (user_id, fingerprint)
        )
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS medical_files (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            file_name TEXT NOT NULL,
            file_size INTEGER NOT NULL,
            file_type TEXT NOT NULL,
            validation_status TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """)
        # These indexes serve both owner lookups and newest-first pagination.
        for table in ("prediction_records", "imaging_analyses", "medical_files"):
            cursor.execute(f"CREATE INDEX IF NOT EXISTS idx_{table}_history ON {table}(user_id, created_at DESC)")
        # Email already has a UNIQUE index. The composite indexes cover user_id.
        for old in ("idx_users_email", "idx_predictions_user_id", "idx_imaging_user_id"):
            cursor.execute(f"DROP INDEX IF EXISTS {old}")

        for field in ("blocked INTEGER DEFAULT 0", "session_version INTEGER DEFAULT 0", "paid_until TEXT"):
            if field.split()[0] not in {row[1] for row in cursor.execute("PRAGMA table_info(users)")}:
                cursor.execute("ALTER TABLE users ADD COLUMN " + field)
        cursor.executescript("""
            CREATE TABLE IF NOT EXISTS administrator (
                id INTEGER PRIMARY KEY CHECK(id=1), login_hash TEXT, password_hash TEXT,
                session_hash TEXT, expires INTEGER, attempts INTEGER DEFAULT 0, locked_until INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS monthly_plan (
                id INTEGER PRIMARY KEY CHECK(id=1), amount TEXT, currency TEXT, instructions TEXT, revision TEXT
            );
            CREATE TABLE IF NOT EXISTS payments (
                id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), amount TEXT NOT NULL,
                currency TEXT NOT NULL, reference TEXT NOT NULL, receipt BLOB NOT NULL, digest TEXT NOT NULL,
                status TEXT DEFAULT 'pending', created_at TEXT NOT NULL, reviewed_at TEXT, expires TEXT
            );
            CREATE UNIQUE INDEX IF NOT EXISTS users_username_ci ON users(lower(trim(username)));
            CREATE UNIQUE INDEX IF NOT EXISTS users_email_ci ON users(lower(trim(email)));
            CREATE INDEX IF NOT EXISTS payment_access ON payments(user_id,status,expires);
            CREATE UNIQUE INDEX IF NOT EXISTS pending_user ON payments(user_id) WHERE status='pending';
            CREATE UNIQUE INDEX IF NOT EXISTS paid_reference ON payments(reference) WHERE status!='rejected';
            CREATE UNIQUE INDEX IF NOT EXISTS paid_image ON payments(digest) WHERE status!='rejected';
        """)
        # Preserve historical records while permanently disabling the former shared account.
        cursor.execute("UPDATE users SET blocked=1,password_hash='' WHERE id='demo_patient_uuid_001'")
        conn.commit()
    except Exception as e:
        logger.error(f"Failed to initialize SQLite database: {e}")
        raise
    finally:
        conn.close()


def db_save_file_metadata(record: dict) -> None:
    conn = get_connection()
    try:
        with conn:
            conn.execute("""
                INSERT INTO medical_files
                (id, user_id, file_name, file_size, file_type, validation_status, created_at)
                VALUES (:id, :user_id, :file_name, :file_size, :file_type, :validation_status, :created_at)
            """, record)
    finally:
        conn.close()


def db_list_file_metadata(user_id: str) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM medical_files WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
        )
        return [dict(row, storage_path=None) for row in rows]
    finally:
        conn.close()


def check_database() -> None:
    conn = get_connection()
    try:
        conn.execute("SELECT id FROM medical_files LIMIT 1").fetchone()
    finally:
        conn.close()


# User CRUD

def db_get_user_by_email(email: str) -> Optional[dict]:
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE email = ?", (email.lower().strip(),))
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def db_get_user_by_id(user_id: str) -> Optional[dict]:
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def db_create_user(
    user_id: str,
    email: str,
    password_hash: str,
    full_name: str,
    username: str,
    date_of_birth: str,
) -> dict:
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    norm_email = email.lower().strip()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO users (id, email, password_hash, full_name, username, date_of_birth, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, norm_email, password_hash, full_name, username, date_of_birth, now),
        )
        cursor.execute(
            """
            INSERT OR REPLACE INTO profiles (id, email, full_name, username, date_of_birth, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, norm_email, full_name, username, date_of_birth, now),
        )
        conn.commit()
        return {
            "id": user_id,
            "email": norm_email,
            "full_name": full_name,
            "username": username,
            "date_of_birth": date_of_birth,
            "created_at": now,
        }
    finally:
        conn.close()


# ==========================================
# Profile CRUD
# ==========================================

def db_get_profile(user_id: str) -> Optional[dict]:
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM profiles WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        if row:
            return dict(row)
        # Fallback to users table if profile not present
        cursor.execute("SELECT id, email, full_name, username, date_of_birth, created_at as updated_at FROM users WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def db_upsert_profile(user_id: str, email: str, updates: dict) -> dict:
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    try:
        conn.execute("BEGIN IMMEDIATE")
        current = db_get_profile(user_id) or {"id": user_id, "email": email}
        current.update(updates)
        if "username" in updates:
            conn.execute("UPDATE users SET username=? WHERE id=?", (updates["username"], user_id))
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT OR REPLACE INTO profiles (id, email, full_name, username, date_of_birth, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                current.get("email", email),
                current.get("full_name"),
                current.get("username"),
                str(current.get("date_of_birth", "")),
                now,
            ),
        )
        conn.commit()
        return current
    finally:
        conn.close()


# ==========================================
# Prediction Records CRUD
# ==========================================

def db_save_prediction(
    record_id: str,
    user_id: str,
    input_data: dict,
    result: dict,
    model_version: str,
) -> str:
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    # The scan already lives in imaging_analyses. Avoid two extra copies of its overlay.
    if result.get("imaging_analysis_id"):
        input_data = {k: v for k, v in input_data.items() if k != "imaging_analysis"}
        result = {k: v for k, v in result.items() if k != "imaging_analysis"}
    result_label = result.get("result_label", "")
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO prediction_records (id, user_id, input_data, result, result_label, model_version, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                user_id,
                json.dumps(input_data),
                json.dumps(result),
                result_label,
                model_version,
                now,
            ),
        )
        conn.commit()
        return record_id
    finally:
        conn.close()


_SELECT_PREDICTIONS = """
    SELECT p.*, a.payload AS scan_payload
    FROM prediction_records AS p
    LEFT JOIN imaging_analyses AS a
      ON a.id = json_extract(p.result, '$.imaging_analysis_id') AND a.user_id = p.user_id
"""


def _prediction_record(row: sqlite3.Row) -> dict:
    data = json.loads(row["input_data"])
    result = json.loads(row["result"])
    if row["scan_payload"]:
        result["imaging_analysis"] = json.loads(row["scan_payload"])
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "input_data": data,
        "inputs": data,
        "result": result,
        "result_label": row["result_label"] or result.get("result_label", ""),
        "model_version": row["model_version"],
        "created_at": row["created_at"],
    }


def db_get_predictions(user_id: str, page: int = 1, page_size: int = 10) -> list[dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            _SELECT_PREDICTIONS + " WHERE p.user_id = ? ORDER BY p.created_at DESC LIMIT ? OFFSET ?",
            (user_id, page_size, (page - 1) * page_size),
        )
        return [_prediction_record(row) for row in rows]
    finally:
        conn.close()


def db_get_prediction_by_id(record_id: str, user_id: str) -> Optional[dict]:
    conn = get_connection()
    try:
        row = conn.execute(
            _SELECT_PREDICTIONS + " WHERE p.id = ? AND p.user_id = ?", (record_id, user_id)
        ).fetchone()
        return _prediction_record(row) if row else None
    finally:
        conn.close()


# ==========================================
# Imaging Analyses CRUD (user-scoped)
# ==========================================

def db_save_imaging_analysis(
    analysis_id: str, user_id: str, payload: dict, fingerprint: str | None = None
) -> str:
    conn = get_connection()
    now = payload.get("created_at") or datetime.now(timezone.utc).isoformat()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO imaging_analyses (
                id, user_id, analysis_status, uploaded_filename,
                imaging_modality, scan_format, detected_disease_task, payload, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                analysis_id,
                user_id,
                str(payload.get("analysis_status", "NOT_ANALYZED")),
                str(payload.get("uploaded_filename", "")),
                str(payload.get("imaging_modality", "")),
                str(payload.get("scan_format", "")),
                str(payload.get("detected_disease_task", "")),
                json.dumps(payload),
                now,
            ),
        )
        if fingerprint and payload.get("analysis_status") == "ANALYSIS_COMPLETED":
            cursor.execute(
                "INSERT OR REPLACE INTO imaging_result_cache VALUES (?, ?, ?)",
                (user_id, fingerprint, analysis_id),
            )
        conn.commit()
        return analysis_id
    finally:
        conn.close()


def db_get_cached_analysis(user_id: str, fingerprint: str) -> Optional[dict]:
    conn = get_connection()
    try:
        row = conn.execute(
            """SELECT a.payload FROM imaging_result_cache AS c
               JOIN imaging_analyses AS a ON a.id = c.analysis_id AND a.user_id = c.user_id
               WHERE c.user_id = ? AND c.fingerprint = ? AND a.analysis_status = 'ANALYSIS_COMPLETED'""",
            (user_id, fingerprint),
        ).fetchone()
        return json.loads(row["payload"]) if row else None
    finally:
        conn.close()


def db_get_imaging_analysis(analysis_id: str, user_id: str) -> Optional[dict]:
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT payload, created_at FROM imaging_analyses WHERE id = ? AND user_id = ?",
            (analysis_id, user_id),
        )
        row = cursor.fetchone()
        if not row:
            return None
        data = json.loads(row["payload"]) if row["payload"] else {}
        data["analysis_id"] = analysis_id
        data["created_at"] = row["created_at"]
        return data
    finally:
        conn.close()


def db_list_imaging_analyses(user_id: str, limit: int = 20) -> list[dict]:
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, payload, created_at FROM imaging_analyses
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (user_id, limit),
        )
        rows = cursor.fetchall()
        out = []
        for r in rows:
            data = json.loads(r["payload"]) if r["payload"] else {}
            data["analysis_id"] = r["id"]
            data["created_at"] = r["created_at"]
            out.append(data)
        return out
    finally:
        conn.close()


# Ensure tables exist on import
init_db()
