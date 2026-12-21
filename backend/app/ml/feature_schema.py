"""
Feature schema for the HepatoCare AI liver cancer risk model.
Defines all 10 input features with metadata and expected model order.
"""

FEATURE_SCHEMA = {
    "age": {
        "name": "Age",
        "type": "integer",
        "range": [18, 125],
        "unit": "years",
        "description": "Patient age in years. Risk of liver cancer increases with age.",
    },
    "gender": {
        "name": "Gender",
        "type": "categorical",
        "options": {"Male": 1, "Female": 0},
        "unit": None,
        "description": "Biological sex. Males have a higher incidence of hepatocellular carcinoma.",
    },
    "bmi": {
        "name": "Body Mass Index",
        "type": "float",
        "range": [10.0, 250.0],
        "unit": "kg/m²",
        "description": "Body Mass Index. Covers all human physiology up to world record maxima without artificial capping.",
    },
    "alcohol_consumption": {
        "name": "Alcohol Consumption",
        "type": "float",
        "range": [0.0, 250.0],
        "unit": "units/week",
        "description": "Weekly alcohol consumption in standard units. Heavy drinking is a major risk factor for liver cirrhosis and cancer.",
    },
    "smoking": {
        "name": "Smoking Status",
        "type": "categorical",
        "options": {"Never": 0, "Former": 1, "Current": 2},
        "unit": None,
        "description": "Smoking history. Smoking compounds liver cancer risk, especially with other risk factors.",
    },
    "genetic_risk": {
        "name": "Genetic Risk",
        "type": "categorical",
        "options": {"Low": 0, "Medium": 1, "High": 2},
        "unit": None,
        "description": "Family history / genetic predisposition level. Hereditary conditions such as hemochromatosis elevate risk.",
    },
    "physical_activity": {
        "name": "Physical Activity",
        "type": "float",
        "range": [0.0, 168.0],
        "unit": "hours/week",
        "description": "Hours of moderate physical activity per week. Higher activity reduces obesity and metabolic syndrome risk.",
    },
    "diabetes": {
        "name": "Diabetes",
        "type": "boolean",
        "options": {True: 1, False: 0},
        "unit": None,
        "description": "Presence of Type 2 Diabetes Mellitus. Diabetes is an independent risk factor for liver cancer via insulin resistance.",
    },
    "hypertension": {
        "name": "Hypertension",
        "type": "boolean",
        "options": {True: 1, False: 0},
        "unit": None,
        "description": "Presence of hypertension. Associated with metabolic syndrome which elevates liver cancer risk.",
    },
    "liver_function_test": {
        "name": "Liver Function Test (ALT)",
        "type": "float",
        "range": [1.0, 10000.0],
        "unit": "U/L",
        "description": "Alanine Aminotransferase (ALT) level. Normal range is 7–56 U/L, but values can reach thousands of U/L in severe liver damage or hepatitis.",
    },
}

# Exact order features must be passed to the model
FEATURE_ORDER = [
    "age",
    "gender",
    "bmi",
    "alcohol_consumption",
    "smoking",
    "genetic_risk",
    "physical_activity",
    "diabetes",
    "hypertension",
    "liver_function_test",
]

RISK_LABELS = {
    0: "Low Risk",
    1: "Medium Risk",
    2: "High Risk",
}
