"""Inference for the project's experimental V8 CT liver lesion classifier."""

import hashlib
import io
import json
import logging
import subprocess
import sys
import os
import tempfile
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
from pathlib import Path
from threading import Lock

import numpy as np

from app.ml.inference.result_validator import MedicalAnalysisOutput
from app.ml.model_loader import MODEL_ARTIFACTS_DIR
from app.ml.preprocessing.dicom_processor import LoadedVolume

logger = logging.getLogger(__name__)

TASK_V8 = "hepatocare_v8"
TASK_NAME = "CT Liver Lesion Classification (Experimental)"
MODEL_NAME = "HepatoCare V8 Fusion CatBoost"
MODEL_VERSION = "8.0-experimental"
LIMITATIONS = "Experimental model evaluated on a reused test set of six scans. For research use only."

_MODEL_DIR = MODEL_ARTIFACTS_DIR / TASK_V8
_CLASSIFIER = "hepatocare_v8_model.pkl"
# SHA-256 of the classifier shipped in HepatoCare_AI_V8_Complete.zip.
_CLASSIFIER_HASH = "20301af44ad98e80f209583063e3872650bece4606071b2a30fc7492c9965c18"
_EXTRACTORS = ("resnet50", "densenet121", "efficientnetb0")
_LOCAL_SKLEARN = Path(sys.prefix) / "v8-sklearn"
_ISOLATED_SKLEARN = os.getenv("V8_SKLEARN_PATH") or (
    str(_LOCAL_SKLEARN) if _LOCAL_SKLEARN.is_dir() else None
)
_lock = Lock()
_models = None


def model_status(verify_checksum: bool = False) -> dict:
    required_files = [_CLASSIFIER, *(f"hepatocare_{name}.keras" for name in _EXTRACTORS)]
    downloaded = all((_MODEL_DIR / name).is_file() for name in required_files)
    checksum_verified = None
    if downloaded and verify_checksum:
        checksum_verified = _classifier_matches((_MODEL_DIR / _CLASSIFIER).read_bytes())
    try:
        compatible = (Path(_ISOLATED_SKLEARN, "scikit_learn-1.6.1.dist-info").is_dir()
                      if _ISOLATED_SKLEARN else version("scikit-learn") == "1.6.1")
        runtime_available = compatible and all(
            find_spec(name) is not None for name in ("tensorflow", "catboost")
        )
    except PackageNotFoundError:
        runtime_available = False
    return {
        "model_id": TASK_V8,
        "disease_name": TASK_NAME,
        "task_type": "lesion_classification",
        "architecture": MODEL_NAME,
        "source_url": "",
        "dataset": "LiMT (project training export)",
        "published_metrics": {},
        "version": MODEL_VERSION,
        "supported_modality": "CT",
        "supported_input_formats": ["NIFTI"],
        "preprocessing_requirements": "A complete CT and a matching whole-liver mask, both in NIfTI format.",
        "validation_status": "experimental",
        "checkpoint_downloaded": downloaded,
        "checksum_verified": checksum_verified,
        "available": downloaded and checksum_verified is not False and runtime_available,
        "limitations": LIMITATIONS,
    }


def _classifier_matches(data: bytes) -> bool:
    return hashlib.sha256(data).hexdigest() == _CLASSIFIER_HASH


def _load_models():
    global _models
    if _models is None:
        if os.name == "nt":
            # The default oneDNN kernels were slower for these encoders on the Windows CPU runtime.
            os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")
        import joblib
        from tensorflow.keras.models import load_model

        classifier_bytes = (_MODEL_DIR / _CLASSIFIER).read_bytes()
        if not _classifier_matches(classifier_bytes):
            raise ValueError("Unexpected V8 classifier checksum.")
        bundle = joblib.load(io.BytesIO(classifier_bytes))
        extractors = tuple(
            load_model(_MODEL_DIR / f"hepatocare_{name}.keras", compile=False, safe_mode=True)
            for name in _EXTRACTORS
        )
        _models = bundle, extractors
    return _models


def _predict(bundle: dict, feature_groups: dict) -> tuple[float, float]:
    row = []
    for name in bundle["feature_order"]:
        values = feature_groups[name]
        if values.shape != (bundle["feature_groups"][name],):
            raise ValueError(f"Unexpected V8 feature shape for {name}.")
        row.append(values)

    classifier = bundle["model"]
    positive_index = list(classifier.classes_).index(1)
    score = float(classifier.predict_proba(np.concatenate(row)[None, :])[0, positive_index])
    threshold = float(bundle["threshold"])
    if not (0 <= score <= 1 and 0 < threshold < 1):
        raise ValueError("Invalid V8 score or threshold.")
    return score, threshold


def _score_in_process(volume, mask, spacing):
    from app.ml.preprocessing.hepatocare_v8 import extract_all_features

    if version("scikit-learn") != "1.6.1":
        raise RuntimeError("V8 requires scikit-learn 1.6.1 in the worker.")
    bundle, extractors = _load_models()
    return _predict(bundle, extract_all_features(volume, mask, spacing, *extractors))


def _score(volume, mask, spacing):
    if not _ISOLATED_SKLEARN:
        return _score_in_process(volume, mask, spacing)

    # Keep V8's training-time sklearn version separate from the clinical models.
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)
        np.savez(path / "input.npz", volume=volume, mask=mask, spacing=spacing)
        env = dict(os.environ, PYTHONPATH=str(Path(_ISOLATED_SKLEARN).resolve()))
        env.pop("V8_SKLEARN_PATH", None)
        subprocess.run([sys.executable, "-m", "app.ml.models.hepatocare_v8", directory],
                       cwd=Path(__file__).resolve().parents[3], env=env, check=True, timeout=600)
        return json.loads((path / "output.json").read_text())


def run_v8_analysis(
    loaded: LoadedVolume,
    filename: str,
    liver_mask: tuple[str, bytes],
) -> MedicalAnalysisOutput:
    result = MedicalAnalysisOutput(
        analysis_status="NOT_ANALYZED",
        processing_status="failed",
        uploaded_filename=filename,
        imaging_modality=loaded.modality,
        scan_format=loaded.source_format,
        detected_disease_task=TASK_NAME,
        prediction_or_segmentation_result=None,
        model_name=MODEL_NAME,
        model_version=MODEL_VERSION,
        model_source="HepatoCare AI V8 training export",
        warnings=[*loaded.warnings, LIMITATIONS],
    )
    if any(not 0.05 < spacing <= 20 for spacing in loaded.spacing_mm):
        result.analysis_status = "INCONCLUSIVE"
        result.explanation = "V8 requires valid CT voxel spacing."
        return result

    if not model_status()["available"]:
        result.processing_status = "weights_missing"
        result.explanation = "The V8 model files or runtime dependencies are unavailable on the server."
        return result

    try:
        from app.ml.preprocessing.hepatocare_v8 import load_liver_mask

        mask_filename, mask_data = liver_mask
        suffix = ".nii.gz" if mask_filename.lower().endswith(".nii.gz") else ".nii"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / f"liver_mask{suffix}"
            path.write_bytes(mask_data)
            mask = load_liver_mask(path, loaded.volume.shape, loaded.affine)
    except Exception as exc:
        logger.warning("V8 could not read the liver mask (%s).", type(exc).__name__)
        result.analysis_status = "INCONCLUSIVE"
        result.explanation = "Provide a readable 3D whole-liver mask that overlaps the CT in physical space."
        return result

    # Use the same adult volume plausibility bounds as result_validator.
    mask_ml = float(mask.sum() * np.prod(loaded.spacing_mm) / 1000)
    if not 150 <= mask_ml <= 6000:
        result.analysis_status = "INCONCLUSIVE"
        result.processing_status = "incomplete_scan"
        result.explanation = (
            f"The mask covers {mask_ml:.1f} mL, outside the app's adult whole-liver range "
            "(150–6000 mL). Verify the CT, voxel spacing and mask alignment."
        )
        return result

    try:
        with _lock:
            score, threshold = _score(loaded.volume, mask, loaded.spacing_mm)
    except Exception:
        logger.exception("V8 model inference failed.")
        result.explanation = "The V8 classifier could not process this scan."
        return result

    result.analysis_status = "ANALYSIS_COMPLETED"
    result.processing_status = "completed"
    result.prediction_or_segmentation_result = (
        "Experimental flag for a liver lesion" if score >= threshold else "No liver lesion detected above the experimental V8 threshold."
    )
    result.explanation = "V8 compared its uncalibrated lesion score with the threshold saved during training."
    result.findings = {"lesion_score": score, "decision_threshold": threshold}
    return result

if __name__ == "__main__":
    directory = Path(sys.argv[1])
    with np.load(directory / "input.npz", allow_pickle=False) as data:
        result = _score_in_process(data["volume"], data["mask"], tuple(data["spacing"]))
    (directory / "output.json").write_text(json.dumps(result, allow_nan=False))
