import pandas as pd
from app.prediction.features import build_features


def test_lags_and_no_leakage():
    df = pd.DataFrame({
        "week_start_date": pd.date_range("2024-01-01", periods=10, freq="W-MON"),
        "price_per_kg": range(10, 20),
    })
    feature = build_features(df, 1)
    row = feature.iloc[4]
    assert row["lag_1"] == 17
    assert row["lag_2"] == 16
