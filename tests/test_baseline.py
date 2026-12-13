import pandas as pd
from app.prediction.baseline import seasonal_naive


def test_previous_year_value():
    dates = pd.date_range("2024-01-01", periods=53, freq="W-MON")
    values = list(range(53))
    frame = pd.DataFrame({"week_start_date": dates, "price_per_kg": values})
    target = pd.Timestamp("2025-01-06")
    pred = seasonal_naive(frame, 1, [target])
    assert pred == [0.0] or pred == [1.0]
