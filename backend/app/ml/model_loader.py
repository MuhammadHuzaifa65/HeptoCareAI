"""
Model loader for HepatoCare AI.
Loads MLP classifier, Random Forest classifier, and preprocessor from model_artifacts/.
"""

import os
import logging
import pickle
from pathlib import Path
from typing import Optional, Any

logger = logging.getLogger(__name__)

MODEL_ARTIFACTS_DIR = Path(__file__).parent.parent.parent / "model_artifacts"
MODEL_VERSION = "1.0.0"

_mlp_model: Optional[Any] = None
_rf_model: Optional[Any] = None
_preprocessor: Optional[Any] = None
_models_loaded: bool = False


def _load_pickle(filename: str) -> Optional[Any]:
    path = MODEL_ARTIFACTS_DIR / filename
    if not path.exists():
        logger.warning(f"Model artifact not found: {path}")
        return None
    try:
        with open(path, "rb") as f:
            obj = pickle.load(f)
        logger.info(f"Loaded model artifact: {filename}")
        return obj
    except Exception as e:
        logger.error(f"Failed to load {filename}: {e}")
        return None


def load_models() -> bool:
    """Load all model artifacts. Returns True if at least the MLP model loaded."""
    global _mlp_model, _rf_model, _preprocessor, _models_loaded

    _preprocessor = _load_pickle("preprocessor.pkl")
    _mlp_model = _load_pickle("mlp_model.pkl")
    _rf_model = _load_pickle("rf_model.pkl")

    if _mlp_model is not None:
        _models_loaded = True
        logger.info("HepatoCare AI models loaded successfully.")
    else:
        _models_loaded = False
        logger.warning(
            "MLP model not available. Screening will operate in demo mode with rule-based fallback."
        )

    return _models_loaded


def get_mlp_model() -> Optional[Any]:
    return _mlp_model


def get_rf_model() -> Optional[Any]:
    return _rf_model


def get_preprocessor() -> Optional[Any]:
    return _preprocessor


def are_models_loaded() -> bool:
    return _models_loaded


def get_imaging_models_summary(verify_checksums: bool = False) -> list[dict]:
    """Return availability & metadata for all registered pretrained medical imaging models."""
    from app.ml.model_registry import list_registry_status
    from app.ml.models.hepatocare_v8 import model_status

    return [*list_registry_status(verify_hashes=verify_checksums), model_status(verify_checksums)]
