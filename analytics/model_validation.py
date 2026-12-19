import numpy as np
import pandas as pd
from loguru import logger


def rmse(y_true, y_pred) -> float:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    return float(np.sqrt(np.mean((y_true - y_pred) ** 2)))


def chronological_split(df: pd.DataFrame, test_fraction: float = 0.2):
    n_test = max(1, int(len(df) * test_fraction))
    train = df.iloc[: len(df) - n_test].reset_index(drop=True)
    test = df.iloc[len(df) - n_test:].reset_index(drop=True)
    return train, test


def naive_baseline_forecast(train: pd.DataFrame, test: pd.DataFrame, target_col: str) -> dict:
    actual = test[target_col].values
    prev_values = pd.concat([train[target_col].tail(1), test[target_col]]).values[:-1]
    error = rmse(actual, prev_values)
    return {
        "method": "naive persistence (tomorrow = today)",
        "rmse": round(error, 5),
        "n_test": len(actual),
    }


def no_change_baseline_forecast(test: pd.DataFrame, target_col: str) -> dict:
    actual = test[target_col].values
    error = rmse(actual, np.zeros(len(actual)))
    return {
        "method": "no change (price tomorrow = price today, i.e. 0% return)",
        "rmse": round(error, 5),
        "n_test": len(actual),
    }


def compare_to_baselines(model_rmse: float, train: pd.DataFrame, test: pd.DataFrame,
                         target_col: str) -> dict:
    no_change = no_change_baseline_forecast(test, target_col)
    persistence = naive_baseline_forecast(train, test, target_col)
    primary = no_change["rmse"]
    return {
        "baseline_method": no_change["method"],
        "baseline_rmse": primary,
        "beats_baseline": bool(model_rmse < primary),
        "improvement_pct": round((1 - model_rmse / primary) * 100, 2) if primary else None,
        "persistence_baseline_rmse": persistence["rmse"],
    }


def granger_causality(df: pd.DataFrame, cause_col: str, effect_col: str, max_lag: int = 5) -> dict:
    from statsmodels.tsa.stattools import grangercausalitytests

    data = df[[effect_col, cause_col]].dropna()
    usable_lag = min(max_lag, len(data) // 5 - 1)
    usable_lag = max(1, usable_lag)

    try:
        results = grangercausalitytests(data.values, maxlag=usable_lag)
    except Exception as e:
        logger.warning(f"[ModelValidation] Granger causality test failed: {e}")
        return {"error": str(e)}

    p_values = {int(lag): round(float(res[0]["ssr_ftest"][1]), 5) for lag, res in results.items()}
    best_lag = min(p_values, key=p_values.get)

    return {
        "cause": cause_col,
        "effect": effect_col,
        "p_values_by_lag": p_values,
        "most_significant_lag": best_lag,
        "min_p_value": p_values[best_lag],
        "significant_at_5pct": p_values[best_lag] < 0.05,
        "interpretation": (
            f"{'Rejects' if p_values[best_lag] < 0.05 else 'Fails to reject'} the null "
            f"that {cause_col} does NOT Granger-cause {effect_col} "
            f"(best p-value {p_values[best_lag]:.4f} at lag {best_lag})."
        ),
    }
