"""
HepatoCare AI - FastAPI main application entry point.
Serves both the REST API (/api/v1) and the compiled React frontend UI.
"""

import logging
import os
import sqlite3
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app.core.config import settings
from app.core.db import init_db, check_database
from app.core.supabase_client import get_supabase
from app.api.billing import bootstrap_admin_from_env
from app.api.router import api_router
from app.ml.model_loader import load_models, are_models_loaded

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

FRONTEND_DIST_DIR = Path(__file__).parent.parent.parent / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("HepatoCare AI backend starting up...")
    init_db()
    logger.info("Local SQLite database initialized.")
    if settings.ADMIN_USERNAME and settings.ADMIN_PASSWORD:
        try:
            if bootstrap_admin_from_env(settings.ADMIN_USERNAME, settings.ADMIN_PASSWORD.get_secret_value()):
                logger.info("Administrator account configured from environment variables.")
        except ValueError as exc:
            logger.warning("ADMIN_USERNAME/ADMIN_PASSWORD ignored: %s", exc)
    models_ok = load_models()
    if models_ok:
        logger.info("ML models loaded successfully.")
    else:
        logger.warning("ML models not loaded — running with rule-based fallback.")

    logger.info(f"Frontend URL: {settings.FRONTEND_URL}")
    logger.info(f"Backend URL:  {settings.BACKEND_URL}")
    logger.info("Database mode: %s", "Supabase + SQLite" if get_supabase() else "SQLite")
    logger.info(f"OpenAI configured: {bool(settings.OPENAI_API_KEY)}")
    yield
    # Shutdown
    logger.info("HepatoCare AI backend shutting down.")


app = FastAPI(
    title="HepatoCare AI API",
    description=(
        "AI-powered liver cancer screening web application backend. "
        "Provides risk prediction, medical file upload, educational chatbot, and user management."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

# Compression + CORS
_cors_origins = [
    settings.FRONTEND_URL,
    settings.BACKEND_URL,
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]
_railway_domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
if _railway_domain:
    _cors_origins.append(f"https://{_railway_domain}")
_cors_origins = list(dict.fromkeys(o for o in _cors_origins if o))

app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def private_api(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/v1/"):
        response.headers["Cache-Control"] = "no-store"
    return response


# Mount all API routes
app.include_router(api_router, prefix="/api/v1")


@app.get("/health", tags=["health"])
def health_check():
    try:
        check_database()
    except sqlite3.Error as exc:
        raise HTTPException(status_code=503, detail="Local database unavailable") from exc
    hosted = get_supabase() is not None
    return {
        "status": "ok",
        "version": "1.0.0",
        "database": "supabase+sqlite" if hosted else "sqlite",
        "sqlite_ready": True,
        "supabase_configured": hosted,
        "openai_configured": bool(settings.OPENAI_API_KEY),
        "ml_models_loaded": are_models_loaded(),
    }


# Favicon handler to prevent 404
@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    favicon_svg = FRONTEND_DIST_DIR / "favicon.svg"
    if favicon_svg.exists():
        return FileResponse(favicon_svg, media_type="image/svg+xml")
    return Response(status_code=204)


# Mount static assets if frontend is built
assets_dir = FRONTEND_DIST_DIR / "assets"
if assets_dir.exists():
    app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")


# SPA Fallback: Serve frontend React application for all frontend routes
@app.get("/{full_path:path}", include_in_schema=False)
async def serve_frontend(full_path: str):
    # If file exists in frontend/dist (like favicon, vite.svg) but NOT index.html
    file_path = (FRONTEND_DIST_DIR / full_path).resolve()
    if not file_path.is_relative_to(FRONTEND_DIST_DIR.resolve()):
        raise HTTPException(status_code=404, detail="File not found")
    if full_path and full_path != "index.html" and file_path.is_file():
        return FileResponse(file_path)

    # Default to index.html for React Router (no-store so updated builds load immediately)
    index_html = FRONTEND_DIST_DIR / "index.html"
    if index_html.exists():
        return FileResponse(
            index_html,
            headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
        )
    return {"message": "HepatoCare AI API is running. Visit /api/docs for documentation."}
