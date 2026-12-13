import numpy as np
from scipy.stats import wilcoxon
from sklearn.metrics import mean_absolute_error, mean_squared_error


def metrics(y_true, y_pred):
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)
    mae = mean_absolute_error(y_true, y_pred)
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    mape = float(np.mean(np.abs((y_true - y_pred) / y_true)) * 100) if np.all(y_true != 0) else 0.0
    return mae, rmse, mape


def wilcoxon_p_value(y_true, xgb_pred, baseline_pred):
    xgb_errors = np.abs(np.asarray(y_true) - np.asarray(xgb_pred))
    base_errors = np.abs(np.asarray(y_true) - np.asarray(baseline_pred))
    if len(xgb_errors) < 2 or np.all(xgb_errors == base_errors):
        return 1.0
    return float(wilcoxon(xgb_errors, base_errors).pvalue)
