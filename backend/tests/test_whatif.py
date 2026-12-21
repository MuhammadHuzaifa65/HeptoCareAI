import pytest
from app.schemas.screening import ScreeningInput, WhatIfRequest, WhatIfResult
from app.ml.predictor import predict


def test_whatif_feature_comparison():
    baseline_dict = {
        "age": 40,
        "gender": "Male",
        "bmi": 32.0,
        "alcohol_consumption": 10.0,
        "smoking": "Current",
        "genetic_risk": "High",
        "physical_activity": 1.0,
        "diabetes": True,
        "hypertension": True,
        "liver_function_test": 45.0,
    }

    # Scenario with lifestyle improvements
    scenario_dict = dict(baseline_dict)
    scenario_dict["bmi"] = 24.0
    scenario_dict["alcohol_consumption"] = 1.0
    scenario_dict["smoking"] = "Never"
    scenario_dict["physical_activity"] = 5.0

    baseline_input = ScreeningInput(**baseline_dict)
    scenario_input = ScreeningInput(**scenario_dict)

    baseline_res = predict(baseline_input)
    scenario_res = predict(scenario_input)

    assert baseline_res is not None
    assert scenario_res is not None

    # Detect changed fields
    changed = [
        k for k in scenario_dict
        if scenario_dict[k] != baseline_dict[k]
    ]

    assert set(changed) == {"bmi", "alcohol_consumption", "smoking", "physical_activity"}
