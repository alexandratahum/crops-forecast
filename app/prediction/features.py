import pandas as pd
import numpy as np

FEATURE_COLUMNS = ["lag_1", "lag_2", "lag_3", "lag_4", "roll_mean_4", "roll_std_4", "week_of_year"]


def clean_weekly_series(df):
    out = df.copy()
    out["week_start_date"] = pd.to_datetime(out["week_start_date"])
    out["price_per_kg"] = pd.to_numeric(out["price_per_kg"], errors="coerce")
    out = out[out["price_per_kg"] > 0].copy()
    out = out.sort_values("week_start_date").drop_duplicates("week_start_date", keep="last")
    if out.empty:
        return out, []
    out = out.set_index("week_start_date").asfreq("W-MON")
    missing = out.index[out["price_per_kg"].isna()].tolist()
    short_missing = []
    filled = out["price_per_kg"].copy()
    for date in out.index:
        pass
    # Interpolate only gaps of at most two consecutive weeks.
    is_na = filled.isna()
    groups = (~is_na).cumsum()
    for _, idx in filled[is_na].groupby(groups):
        pass
    for i in range(len(filled)):
        if pd.isna(filled.iloc[i]):
            left = i - 1
            right = i + 1
            gap_start = i
            while gap_start > 0 and pd.isna(filled.iloc[gap_start - 1]):
                gap_start -= 1
            gap_end = i
            while gap_end + 1 < len(filled) and pd.isna(filled.iloc[gap_end + 1]):
                gap_end += 1
            if gap_end - gap_start + 1 <= 2 and gap_start > 0 and gap_end + 1 < len(filled):
                filled.iloc[gap_start:gap_end + 1] = np.linspace(
                    filled.iloc[gap_start - 1], filled.iloc[gap_end + 1], gap_end - gap_start + 3
                )[1:-1]
                short_missing.extend(filled.index[gap_start:gap_end + 1].tolist())
    out["price_per_kg"] = filled
    out = out.dropna(subset=["price_per_kg"])
    out = out.reset_index()
    return out, [d.strftime("%Y-%m-%d") for d in short_missing]


def build_features(df, horizon):
    data = df.sort_values("week_start_date").copy()
    data["week_start_date"] = pd.to_datetime(data["week_start_date"])
    price = data["price_per_kg"]
    data["lag_1"] = price.shift(1)
    data["lag_2"] = price.shift(2)
    data["lag_3"] = price.shift(3)
    data["lag_4"] = price.shift(4)
    data["roll_mean_4"] = price.shift(1).rolling(4).mean()
    data["roll_std_4"] = price.shift(1).rolling(4).std().fillna(0)
    data["week_of_year"] = data["week_start_date"].dt.isocalendar().week.astype(int)
    data["target"] = price.shift(-horizon)
    return data.dropna(subset=FEATURE_COLUMNS + ["target"]).copy()
