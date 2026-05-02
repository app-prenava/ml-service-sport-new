import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, roc_auc_score
from sklearn.model_selection import train_test_split, cross_val_score

from ml.preprocess import clean_dataset
from ml.feature_spec import MODEL_FEATURES


def main() -> None:
    data_path = Path("data/maternal_health.csv")
    artifact_dir = Path("artifacts")
    artifact_dir.mkdir(exist_ok=True)

    df = pd.read_csv(data_path)
    df = clean_dataset(df)

    missing_features = [f for f in MODEL_FEATURES if f not in df.columns]
    if missing_features:
        raise ValueError(f"Missing required model features: {missing_features}")

    X = df[MODEL_FEATURES].copy()
    y = df["risk_level"].copy()

    X_train, X_test, y_train, y_test = train_test_split(
        X, y,
        test_size=0.2,
        random_state=42,
        stratify=y
    )

    model = RandomForestClassifier(
        n_estimators=100,
        max_depth=7,
        min_samples_split=5,
        min_samples_leaf=2,
        class_weight="balanced",
        random_state=42
    )

    model.fit(X_train, y_train)

    y_pred = model.predict(X_test)
    y_prob = model.predict_proba(X_test)[:, 1]

    acc = accuracy_score(y_test, y_pred)
    auc = roc_auc_score(y_test, y_prob)
    cv_scores = cross_val_score(model, X_train, y_train, cv=5, scoring="accuracy")

    joblib.dump(model, artifact_dir / "model.joblib")

    metadata = {
        "model_name": "RandomForestClassifier",
        "model_version": "rf_v1",
        "features": MODEL_FEATURES,
        "label_mapping": {"0": "low", "1": "high"},
        "metrics": {
            "test_accuracy": round(acc, 6),
            "test_auc": round(auc, 6),
            "cv_mean_accuracy": round(float(cv_scores.mean()), 6),
            "cv_std_accuracy": round(float(cv_scores.std()), 6),
        },
        "classification_report": classification_report(
            y_test, y_pred, target_names=["low", "high"], output_dict=True
        ),
    }

    with open(artifact_dir / "metadata.json", "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    print("Training selesai.")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()