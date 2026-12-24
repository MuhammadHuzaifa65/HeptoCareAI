"""Compatibility checks for the committed clinical artifacts and optional V8 worker."""
import warnings

import pytest
from sklearn.exceptions import InconsistentVersionWarning

from app.ml import model_loader
from app.ml.models import hepatocare_v8


def test_clinical_artifacts_match_installed_sklearn():
    with warnings.catch_warnings():
        warnings.simplefilter("error", InconsistentVersionWarning)
        for filename in ("preprocessor.pkl", "mlp_model.pkl", "rf_model.pkl"):
            assert model_loader._load_pickle(filename) is not None, filename


def test_v8_rejects_incompatible_worker_before_loading_models(monkeypatch):
    monkeypatch.setattr(hepatocare_v8, "version", lambda package: "1.9.1")
    with pytest.raises(RuntimeError, match="1.6.1"):
        hepatocare_v8._score_in_process(None, None, None)
