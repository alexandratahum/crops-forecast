import pandas as pd


def seasonal_naive(series, horizon_weeks, test_dates):
    """Use actual price from 52 weeks before the target date."""
    frame = series.sort_values("week_start_date").copy()
    frame["week_start_date"] = pd.to_datetime(frame["week_start_date"])
    lookup = dict(zip(frame["week_start_date"], frame["price_per_kg"]))
    predictions = []
    for date in test_dates:
        target = pd.Timestamp(date)
        reference = target - pd.Timedelta(weeks=52)
        predictions.append(lookup.get(reference, float("nan")))
    return predictions
