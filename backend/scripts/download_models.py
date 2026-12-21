"""
Download and SHA256-verify official pretrained medical imaging model weights
registered in app.ml.model_registry.

Usage:
    python scripts/download_models.py
    python scripts/download_models.py --models ct_liver_segmentation ct_liver_tumor_segmentation
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from huggingface_hub import hf_hub_download

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ml.model_registry import MODEL_REGISTRY, PRETRAINED_DIR  # noqa: E402


def download_and_verify(model_ids: list[str] | None = None) -> int:
    PRETRAINED_DIR.mkdir(parents=True, exist_ok=True)
    selected = model_ids or [
        mid for mid, entry in MODEL_REGISTRY.items()
        if entry.validation_status == "validated_pretrained" and entry.hf_repo_id
    ]

    failures = 0
    for model_id in selected:
        entry = MODEL_REGISTRY.get(model_id)
        if not entry or not entry.hf_repo_id or not entry.hf_filename or not entry.checkpoint_path:
            print(f"[SKIP] {model_id}: no downloadable checkpoint defined.")
            continue

        dest = entry.checkpoint_path
        dest.parent.mkdir(parents=True, exist_ok=True)

        if entry.is_downloaded() and entry.verify_checksum():
            print(f"[OK]   {model_id}: already downloaded and SHA256 verified at {dest}")
            continue

        print(f"[DOWN] {model_id}: downloading {entry.hf_repo_id}/{entry.hf_filename} ...")
        try:
            cached = hf_hub_download(repo_id=entry.hf_repo_id, filename=entry.hf_filename)
            shutil.copyfile(cached, dest)
            if entry.verify_checksum():
                print(f"[OK]   {model_id}: SHA256 verified -> {dest}")
            else:
                print(f"[FAIL] {model_id}: SHA256 mismatch! Removing untrusted file {dest}")
                dest.unlink(missing_ok=True)
                failures += 1
        except Exception as exc:
            print(f"[ERR]  {model_id}: download failed: {exc}")
            failures += 1

    return 1 if failures else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download & verify HepatoCare AI pretrained models.")
    parser.add_argument("--models", nargs="*", help="Optional subset of model IDs to download.")
    args = parser.parse_args()
    raise SystemExit(download_and_verify(args.models))
