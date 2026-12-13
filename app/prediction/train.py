import joblib
import pandas as pd
from pathlib import Path
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
from xgboost import XGBRegressor
from .features import build_features, FEATURE_COLUMNS


def train_horizon(frame, horizon, model_path):
    data = build_features(frame, horizon)
    if len(data) < 20:
        return None
    split = max(12, int(len(data) * 0.25))
    train = data.iloc[:-split]
    test = data.iloc[-split:]
    if len(train) < 8:
        return None
    grid = {
        "n_estimators": [50, 100],
        "max_depth": [3, 5],
        "learning_rate": [0.05, 0.1],
    }
    cv = TimeSeriesSplit(n_splits=min(3, len(train) - 1))
    search = GridSearchCV(
        XGBRegressor(objective="reg:squarederror", random_state=42),
        grid, cv=cv, scoring="neg_mean_absolute_error", n_jobs=1,
    )
    search.fit(train[FEATURE_COLUMNS], train["target"])
    model = search.best_estimator_
    Path(model_path).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, model_path)
    pred = model.predict(test[FEATURE_COLUMNS])
    return model, train, test, pred
