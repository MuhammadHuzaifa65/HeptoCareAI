# ==============================================================================
# HepatoCare AI - Production Multi-Stage Dockerfile (Railway / Docker)
# Builds the React 19 + Vite frontend, installs CPU-only PyTorch + FastAPI
# backend dependencies, and downloads SHA-256 verified pretrained 3D medical
# imaging checkpoints alongside the bundled clinical MLP + RF models.
# ==============================================================================

# ---------- Stage 1: Build Frontend ----------
FROM node:22-slim AS frontend-builder

WORKDIR /app/frontend

COPY frontend/package*.json ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

COPY frontend/ ./

# Optional Vite build-time env vars (Railway passes service variables as build args)
ARG VITE_SUPABASE_URL=""
ARG VITE_SUPABASE_ANON_KEY=""
ARG VITE_BACKEND_URL=""
ARG VITE_DATABASE_MODE=""
ENV VITE_SUPABASE_URL=$VITE_SUPABASE_URL \
    VITE_SUPABASE_ANON_KEY=$VITE_SUPABASE_ANON_KEY \
    VITE_BACKEND_URL=$VITE_BACKEND_URL \
    VITE_DATABASE_MODE=$VITE_DATABASE_MODE

RUN npm run build


# ---------- Stage 2: Backend + Model Artifacts + Static UI ----------
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Minimal native runtime libraries for PyTorch, SimpleITK, and PyMuPDF
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    libglib2.0-0 \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/backend

# Install CPU-only PyTorch first to avoid pulling multi-GB CUDA wheels on Railway
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu "torch>=2.8.0" \
    && pip install --no-cache-dir -r requirements.txt

# Copy backend source and committed clinical model artifacts (MLP + RF + preprocessor)
COPY backend/ ./

# Download & SHA-256 verify pretrained 3D medical imaging checkpoints (~393 MB total)
# Set DOWNLOAD_PRETRAINED_MODELS=false in Railway build args to skip if using external GPU/volume.
ARG DOWNLOAD_PRETRAINED_MODELS=true
RUN if [ "$DOWNLOAD_PRETRAINED_MODELS" = "true" ]; then \
      python scripts/download_models.py && rm -rf /root/.cache/huggingface; \
    fi

# Copy compiled React frontend into /app/frontend/dist (served by FastAPI)
COPY --from=frontend-builder /app/frontend/dist /app/frontend/dist

EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
