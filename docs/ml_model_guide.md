# HepatoCare AI — Machine Learning Model Integration Guide

This document details the Machine Learning prediction architecture, feature schema, model artifacts, and hybrid inference pipeline in **HepatoCare AI**.

---

## 1. Model Architecture Overview

The HepatoCare AI structured-data risk engine uses a hybrid combination of:
1. **Multi-Layer Perceptron (MLP)**: Deep neural network for non-linear feature interactions.
2. **Random Forest (RF)**: Ensemble tree-based classifier for high-variance tabular robustness.

### Decision Pipeline:
```
User Inputs (Form)
      ↓
Frontend Schema Validation
      ↓
Backend Pydantic Schema Validation (ScreeningInput)
      ↓
Feature Mapping & Type Encoding (FEATURE_ORDER)
      ↓
Preprocessing Pipeline (StandardScaler / OneHotEncoder)
      ↓
MLP Predictor (predict_proba) & Random Forest (predict_proba)
      ↓
Hybrid Ensembling (Averaged Probability Distribution)
      ↓
Class Argmax & Verified Label Mapping (0=Low Risk, 1=High Risk)
      ↓
ScreeningResult Record (with Timestamp, Model Version & Disclaimer)
```

---

## 2. Verified 10-Feature Schema

Features must be ordered exactly as defined in `app/ml/feature_schema.py`:

| Index | Feature Key | Display Name | Type | Valid Range / Categories | Unit |
|---|---|---|---|---|---|
| 0 | `age` | Patient Age | Integer | 18 – 100 | years |
| 1 | `gender` | Biological Sex | Categorical | Male (1), Female (0) | — |
| 2 | `bmi` | Body Mass Index | Float | 10.0 – 60.0 | kg/m² |
| 3 | `alcohol_consumption` | Alcohol Intake | Float | 0.0 – 20.0 | units/week |
| 4 | `smoking` | Smoking Status | Categorical | Never (0), Former (1), Current (2) | — |
| 5 | `genetic_risk` | Genetic / Family Risk | Categorical | Low (0), Medium (1), High (2) | — |
| 6 | `physical_activity` | Physical Activity | Float | 0.0 – 10.0 | hours/week |
| 7 | `diabetes` | Diabetes Mellitus | Boolean | False (0), True (1) | — |
| 8 | `hypertension` | Hypertension | Boolean | False (0), True (1) | — |
| 9 | `liver_function_test` | ALT Level | Float | 7.0 – 56.0 | U/L |

---

## 3. Model Artifact Storage & Loading

Model artifacts reside in:
```
backend/model_artifacts/
├── mlp_model.pkl       # Trained scikit-learn MLPClassifier
├── rf_model.pkl        # Trained scikit-learn RandomForestClassifier
├── preprocessor.pkl    # Fitted preprocessing transformer
└── version.txt         # Semver string (e.g., 1.0.0)
```

### Safety & Graceful Degradation:
In accordance with medical software safety requirements:
- If model artifacts are missing, the system will **never** generate random numbers or fabricated predictions.
- Instead, it returns `model_available: false` and explicitly indicates that a verified clinical model artifact is awaiting deployment.
- When valid model files are loaded, the system automatically activates the hybrid MLP + RF probability pipeline.

---

## 4. Medical Imaging Boundary Notice

> **IMPORTANT CLINICAL BOUNDARY**: The structured-data MLP + Random Forest model operates strictly on clinical lab values, medical history, and lifestyle data. It does **NOT** perform computer vision inference on CT scans, MRIs, or X-rays. Medical imaging files uploaded via the file upload system are validated for integrity, format, and metadata, but are explicitly marked as *not analyzed for oncological diagnosis* until a dedicated convolutional/vision model is clinically validated and configured.
