from pathlib import Path
import pandas as pd
from .features import clean_weekly_series

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DATA_PATH = PROJECT_ROOT / "data" / "sample_weekly_prices.csv"


def load_demo_series(crop_name):
    frame = pd.read_csv(SAMPLE_DATA_PATH, comment="#")
    frame = frame.loc[frame["crop"] == crop_name, ["week_start_date", "price_per_kg"]]
    if frame.empty:
        return frame
    cleaned, _ = clean_weekly_series(frame)
    return cleaned
