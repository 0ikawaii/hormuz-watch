import json
import sys
from pathlib import Path

from loguru import logger

PROCESSED_DIR = Path(__file__).parent.parent / "data" / "processed"
BASELINE_PATH = PROCESSED_DIR / "model_baseline_metrics.json"

RMSE_DRIFT_THRESHOLD_PCT = 25.0
HRI_MEAN_DRIFT_THRESHOLD = 15.0


def load_current_metrics() -> dict:
    metrics = {}

    var_path = PROCESSED_DIR / "price_impact_results.json"
    if var_path.exists():
        with open(var_path) as f:
            var_results = json.load(f)
        oos = var_results.get("out_of_sample_validation") or {}
        if "var_rmse" in oos:
            metrics["var_rmse"] = oos["var_rmse"]

    xgb_path = PROCESSED_DIR / "ml_price_model_results.json"
    if xgb_path.exists():
        with open(xgb_path) as f:
            xgb_results = json.load(f)
        if "xgboost_rmse" in xgb_results:
            metrics["xgboost_rmse"] = xgb_results["xgboost_rmse"]

    hri_path = PROCESSED_DIR / "hormuz_risk_index.csv"
    if hri_path.exists():
        import pandas as pd
        df = pd.read_csv(hri_path)
        if "hri_score" in df.columns and not df.empty:
            metrics["hri_mean_last_30d"] = float(df["hri_score"].tail(30).mean())

    return metrics


def check_drift(current: dict, baseline: dict) -> list:
    findings = []

    for key in ("var_rmse", "xgboost_rmse"):
        if key in current and key in baseline and baseline[key] > 0:
            pct_change = (current[key] - baseline[key]) / baseline[key] * 100
            if pct_change > RMSE_DRIFT_THRESHOLD_PCT:
                findings.append(
                    f"{key} degraded {pct_change:.1f}% vs baseline "
                    f"({baseline[key]:.4f} -> {current[key]:.4f}, "
                    f"threshold {RMSE_DRIFT_THRESHOLD_PCT}%)"
                )

    if "hri_mean_last_30d" in current and "hri_mean_last_30d" in baseline:
        shift = abs(current["hri_mean_last_30d"] - baseline["hri_mean_last_30d"])
        if shift > HRI_MEAN_DRIFT_THRESHOLD:
            findings.append(
                f"HRI 30-day mean shifted {shift:.1f} points vs baseline "
                f"({baseline['hri_mean_last_30d']:.1f} -> {current['hri_mean_last_30d']:.1f}, "
                f"threshold {HRI_MEAN_DRIFT_THRESHOLD})"
            )

    return findings


def main() -> int:
    update_baseline = "--update-baseline" in sys.argv

    current = load_current_metrics()
    if not current:
        logger.warning("[Drift] No current metrics available — nothing to check")
        return 0

    if not BASELINE_PATH.exists():
        logger.info(f"[Drift] No baseline yet — creating one from current metrics: {current}")
        with open(BASELINE_PATH, "w") as f:
            json.dump(current, f, indent=2)
        return 0

    with open(BASELINE_PATH) as f:
        baseline = json.load(f)

    findings = check_drift(current, baseline)

    if findings:
        logger.warning("[Drift] Drift detected:")
        for finding in findings:
            logger.warning(f"  - {finding}")
    else:
        logger.success("[Drift] No drift detected")

    if update_baseline:
        logger.info(f"[Drift] Updating baseline -> {current}")
        with open(BASELINE_PATH, "w") as f:
            json.dump(current, f, indent=2)
        return 0

    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
