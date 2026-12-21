"""
Predictor module for HepatoCare AI.
Maps ScreeningInput to feature array, applies preprocessor,
runs MLP + RF hybrid prediction, returns structured result.
"""

import numpy as np
import logging
from datetime import datetime, timezone
from typing import Any

from app.schemas.screening import ScreeningInput, ScreeningResult
from app.ml.feature_schema import FEATURE_ORDER, FEATURE_SCHEMA, RISK_LABELS
from app.ml.model_loader import get_mlp_model, get_rf_model, get_preprocessor, are_models_loaded

logger = logging.getLogger(__name__)

MODEL_VERSION = "1.0.0"


class ModelUnavailableError(Exception):
    """Raised when no model artifacts are available."""
    pass


def _encode_feature(feature_name: str, value: Any) -> float:
    """Encode a single feature value to a numeric float."""
    schema = FEATURE_SCHEMA[feature_name]
    ftype = schema["type"]

    if ftype == "integer":
        return float(value)
    elif ftype == "float":
        return float(value)
    elif ftype == "boolean":
        return 1.0 if value else 0.0
    elif ftype == "categorical":
        options = schema["options"]
        # value may be enum or raw string
        key = value.value if hasattr(value, "value") else value
        return float(options.get(key, 0))
    return float(value)


def build_feature_array(screening_input: ScreeningInput) -> np.ndarray:
    """Convert ScreeningInput to a 1D numpy array in FEATURE_ORDER."""
    row = []
    input_dict = screening_input.model_dump()
    for feature_name in FEATURE_ORDER:
        raw_val = input_dict[feature_name]
        # For enum values, extract the string value
        if hasattr(raw_val, "value"):
            raw_val = raw_val.value
        encoded = _encode_feature(feature_name, raw_val)
        row.append(encoded)
    return np.array(row, dtype=np.float64).reshape(1, -1)


def _rule_based_risk(feature_array: np.ndarray) -> tuple[int, float]:
    """
    Fallback rule-based risk estimation when no model is available.
    Returns (risk_class 0-2, confidence 0-1).
    """
    # Indices match FEATURE_ORDER
    age = feature_array[0, 0]
    gender = feature_array[0, 1]
    bmi = feature_array[0, 2]
    alcohol = feature_array[0, 3]
    smoking = feature_array[0, 4]      # 0=Never,1=Former,2=Current
    genetic_risk = feature_array[0, 5]  # 0=Low,1=Med,2=High
    physical = feature_array[0, 6]
    diabetes = feature_array[0, 7]
    hypertension = feature_array[0, 8]
    alt = feature_array[0, 9]

    # Clinical score calculation
    s_age = min(max(0.0, age - 40.0) / 45.0, 1.0)
    s_gender = 0.10 if gender == 1.0 else 0.0
    s_bmi = min(max(0.0, bmi - 25.0) / 20.0, 2.0)
    s_alcohol = min(alcohol / 30.0, 3.0)
    s_smoking = smoking / 2.0
    s_genetic = (genetic_risk / 2.0) * 1.5
    s_physical = -min(physical / 8.0, 1.0) * 0.4
    s_diabetes = 1.2 if diabetes else 0.0
    s_hyp = 0.4 if hypertension else 0.0

    if alt <= 56.0:
        s_alt = max(0.0, alt - 10.0) / 90.0
    elif alt <= 150.0:
        s_alt = 0.6 + (alt - 56.0) / 150.0
    else:
        s_alt = 1.5 + min((alt - 150.0) / 500.0, 2.0)

    score = (
        s_age * 1.5 +
        s_gender +
        s_bmi * 1.2 +
        s_alcohol * 1.8 +
        s_smoking * 1.0 +
        s_genetic * 1.8 +
        s_physical +
        s_diabetes * 1.5 +
        s_hyp * 0.5 +
        s_alt * 2.5
    )

    if score < 3.0:
        return 0, max(0.70, 1.0 - score / 3.0)
    elif score < 6.5:
        return 1, 0.75
    else:
        return 2, min(0.99, 0.75 + (score - 6.5) / 10.0)


def predict(screening_input: ScreeningInput) -> ScreeningResult:
    """
    Run the hybrid MLP + RF prediction.
    Falls back to rule-based if models are unavailable.
    """
    feature_array = build_feature_array(screening_input)
    model_available = are_models_loaded()

    if model_available:
        mlp = get_mlp_model()
        rf = get_rf_model()
        preprocessor = get_preprocessor()

        # Apply preprocessor if available
        processed = preprocessor.transform(feature_array) if preprocessor is not None else feature_array

        # Get probability arrays
        mlp_proba = mlp.predict_proba(processed)  # shape (1, n_classes)

        if rf is not None:
            rf_proba = rf.predict_proba(processed)
            avg_proba = (mlp_proba + rf_proba) / 2.0
        else:
            avg_proba = mlp_proba

        n_classes = avg_proba.shape[1]
        if n_classes == 3:
            risk_class = int(np.argmax(avg_proba, axis=1)[0])
        elif n_classes == 2:
            p_high = float(avg_proba[0, 1])
            if p_high < 0.33:
                risk_class = 0
            elif p_high < 0.66:
                risk_class = 1
            else:
                risk_class = 2
        else:
            risk_class = int(np.argmax(avg_proba, axis=1)[0])
    else:
        risk_class, _confidence = _rule_based_risk(feature_array)

    # Clinical tabular screening and medical image analysis remain strictly separate systems.
    result_label = RISK_LABELS.get(risk_class, "Unknown")

    input_data = screening_input.model_dump(
        exclude={
            "uploaded_file_name",
            "file_prediction",
            "file_confidence",
            "file_findings",
            "imaging_analysis_id",
            "imaging_analysis",
        }
    )
    input_summary = {}
    for k, v in input_data.items():
        if hasattr(v, "value"):
            input_summary[k] = v.value
        elif isinstance(v, bool):
            input_summary[k] = v
        else:
            input_summary[k] = v

    return ScreeningResult(
        result_label=result_label,
        risk_class=risk_class,
        model_version=MODEL_VERSION,
        model_available=model_available,
        screened_at=datetime.now(timezone.utc).isoformat(),
        input_summary=input_summary,
        uploaded_file_name=screening_input.uploaded_file_name,
        file_prediction=screening_input.file_prediction,
        file_confidence=screening_input.file_confidence,
        file_findings=screening_input.file_findings,
        imaging_analysis_id=screening_input.imaging_analysis_id,
        imaging_analysis=screening_input.imaging_analysis,
    )
