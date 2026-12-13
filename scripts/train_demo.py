import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app
from app.models import Crop
from app.prediction.demo import load_demo_series
from app.prediction.train import train_horizon


def main():
    app = create_app()
    with app.app_context():
        trained = 0
        for crop in Crop.query.filter_by(is_active=True).all():
            frame = load_demo_series(crop.name_en)
            if frame.empty:
                print(f"No synthetic sample series found for {crop.name_en}.")
                continue
            for horizon in range(1, 5):
                path = ROOT / "ml_models" / f"demo_{crop.id}_h{horizon}.joblib"
                if train_horizon(frame, horizon, path):
                    trained += 1
                else:
                    print(f"Not enough demo weeks for {crop.name_en}, horizon {horizon}.")
        print(f"Trained {trained} synthetic demo models. These are examples, not real-market forecasts.")


if __name__ == "__main__":
    main()
