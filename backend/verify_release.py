"""Smoke-test the private Railway image with synthetic data only."""
import numpy as np

from app.ml import model_loader
from app.ml.models.hepatocare_v8 import _score, model_status

if not model_loader.load_models():
    raise RuntimeError("Clinical model failed to load")
row = model_loader.get_preprocessor().transform([[50, 1, 24, 0, 0, 0, 3, 0, 0, 30]])
for model in (model_loader.get_mlp_model(), model_loader.get_rf_model()):
    probabilities = model.predict_proba(row)
    np.testing.assert_allclose(probabilities.sum(), 1)
print("Clinical predictions OK")
if not model_status(True)["available"]:
    raise RuntimeError("Missing V8 runtime or classifier")
volume = np.random.default_rng(42).normal(60, 15, (64, 64, 4)).astype(np.float32)
mask = np.zeros(volume.shape, dtype=bool)
mask[8:-8, 8:-8, :] = True
score, threshold = _score(volume, mask, (1., 1., 2.))
if not (0 <= score <= 1 and 0 < threshold < 1):
    raise RuntimeError("Invalid V8 score")
print("V8 inference OK")
