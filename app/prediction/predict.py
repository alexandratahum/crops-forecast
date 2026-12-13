import joblib
import pandas as pd
from datetime import timedelta


def predict_next(model_path, frame, latest_price):
    model = joblib.load(model_path)
    frame = frame.sort_values("week_start_date").copy()
    price = frame["price_per_kg"]
    import pandas as pd
    row = pd.DataFrame([{
        "lag_1": price.iloc[-1],
        "lag_2": price.iloc[-2] if len(price) >= 2 else price.iloc[-1],
        "lag_3": price.iloc[-3] if len(price) >= 3 else price.iloc[-1],
        "lag_4": price.iloc[-4] if len(price) >= 4 else price.iloc[-1],
        "roll_mean_4": price.tail(4).mean(),
        "roll_std_4": price.tail(4).std(),
        "week_of_year": int(pd.Timestamp(frame["week_start_date"].iloc[-1]).isocalendar().week),
    }])
    return float(model.predict(row)[0])
