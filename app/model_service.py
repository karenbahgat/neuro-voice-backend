import json
import joblib
import pandas as pd
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_DIR = BASE_DIR / "model_bundle"

model = None
feature_order = None
threshold = None


def load_model():
    global model, feature_order, threshold

    if model is not None:
        return model, feature_order, threshold

    model_path = MODEL_DIR / "xgboost_model.pkl"
    feature_order_path = MODEL_DIR / "feature_order.pkl"
    thresholds_path = MODEL_DIR / "decision_thresholds.json"

    model = joblib.load(model_path)
    feature_order = joblib.load(feature_order_path)

    with open(thresholds_path, "r") as f:
        thresholds = json.load(f)

    threshold = float(thresholds["xgboost"])

    return model, feature_order, threshold


def predict_from_features(features: dict):
    model, feature_order, threshold = load_model()

    row = {}

    for feature_name in feature_order:
        row[feature_name] = features.get(feature_name, 0)

    X = pd.DataFrame([row], columns=feature_order)

    probabilities = model.predict_proba(X)[0]

    prob_healthy = float(probabilities[0])
    prob_parkinson = float(probabilities[1])

    if prob_parkinson >= threshold:
        result = "Parkinson"
        confidence = prob_parkinson
    else:
        result = "Healthy"
        confidence = prob_healthy

    return {
        "result": result,
        "confidence": confidence,
        "prob_healthy": prob_healthy,
        "prob_parkinson": prob_parkinson,
        "threshold": threshold
    }
