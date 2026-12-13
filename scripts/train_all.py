import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pandas as pd
from datetime import date, timedelta
from app import create_app
from app.models import db, Crop, PriceRecord, ModelRun, PRICE_SOURCES
from app.prediction.features import build_features
from app.prediction.train import train_horizon
from app.prediction.baseline import seasonal_naive
from app.prediction.evaluate import metrics, wilcoxon_p_value


def main():
    app = create_app()
    with app.app_context():
        rows = []
        for crop in Crop.query.filter_by(is_active=True).all():
            records = PriceRecord.query.filter(
                PriceRecord.crop_id == crop.id,
                PriceRecord.source.in_(PRICE_SOURCES),
                PriceRecord.week_start_date <= date.today() - timedelta(days=date.today().weekday()),
            ).order_by(PriceRecord.week_start_date).all()
            frame = pd.DataFrame([{
                "week_start_date": r.week_start_date,
                "price_per_kg": r.price_per_kg,
            } for r in records])
            if len(frame) < 57:
                print(f"Crop {crop.name_en} has only {len(frame)} weeks; at least 57 are needed.")
                continue
            for horizon in range(1, 5):
                model_dir = Path(os.getenv("MODEL_DIR", str(ROOT / "ml_models")))
                model_path = model_dir / f"{crop.id}_h{horizon}.joblib"
                result = train_horizon(frame, horizon, model_path)
                if not result:
                    print(f"Crop {crop.name_en} horizon {horizon}: not enough usable weeks.")
                    continue
                model, train, test, xgb_pred = result
                y_true = test["target"].to_numpy()
                test_dates = test["week_start_date"] + pd.to_timedelta(horizon, unit="W")
                baseline_pred = seasonal_naive(frame, horizon, test_dates)
                valid = pd.Series(baseline_pred).notna()
                y_true_v = y_true[valid]
                xgb_v = xgb_pred[valid]
                base_v = pd.Series(baseline_pred)[valid].to_numpy()
                if len(y_true_v) == 0:
                    continue
                xgb_metrics = metrics(y_true_v, xgb_v)
                base_metrics = metrics(y_true_v, base_v)
                p_value = wilcoxon_p_value(y_true_v, xgb_v, base_v)
                beats = xgb_metrics[0] < base_metrics[0] and xgb_metrics[1] < base_metrics[1] and xgb_metrics[2] < base_metrics[2]
                run = ModelRun(
                    crop_id=crop.id, horizon_weeks=horizon,
                    n_train_weeks=len(train), n_test_weeks=len(y_true_v),
                    xgb_mae=xgb_metrics[0], xgb_rmse=xgb_metrics[1], xgb_mape=xgb_metrics[2],
                    naive_mae=base_metrics[0], naive_rmse=base_metrics[1], naive_mape=base_metrics[2],
                    beats_baseline=beats, model_path=str(model_path), wilcoxon_p_value=p_value,
                )
                db.session.add(run)
                rows.append({
                    "Crop": crop.name_en, "Horizon": horizon,
                    "XGB MAE": round(xgb_metrics[0], 3), "XGB RMSE": round(xgb_metrics[1], 3),
                    "XGB MAPE": round(xgb_metrics[2], 2), "Naive MAE": round(base_metrics[0], 3),
                    "Beats baseline": beats, "Wilcoxon p": round(p_value, 4),
                })
        db.session.commit()
        print(pd.DataFrame(rows).to_string(index=False) if rows else "No models were trained.")


if __name__ == "__main__":
    main()
