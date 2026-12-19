import numpy as np
import pandas as pd
import pytest

from model_validation import chronological_split, granger_causality, naive_baseline_forecast, rmse


def test_rmse_zero_for_identical_series():
    assert rmse([1, 2, 3], [1, 2, 3]) == 0.0


def test_rmse_known_value():
    assert rmse([0, 0], [3, 4]) == pytest.approx(3.5355, abs=1e-3)


def test_chronological_split_preserves_order_no_shuffle():
    df = pd.DataFrame({"x": range(10)})
    train, test = chronological_split(df, test_fraction=0.2)
    assert len(train) == 8
    assert len(test) == 2
    assert train["x"].tolist() == list(range(8))
    assert test["x"].tolist() == [8, 9]


def test_naive_baseline_forecast_is_previous_value():
    train = pd.DataFrame({"y": [1.0, 2.0, 3.0]})
    test = pd.DataFrame({"y": [4.0, 5.0]})
    result = naive_baseline_forecast(train, test, "y")
    assert result["rmse"] == pytest.approx(1.0)
    assert result["n_test"] == 2


def test_granger_causality_detects_a_known_causal_relationship():
    rng = np.random.default_rng(42)
    n = 200
    cause = rng.normal(size=n)
    effect = np.zeros(n)
    for i in range(1, n):
        effect[i] = 0.8 * cause[i - 1] + rng.normal(scale=0.1)
    df = pd.DataFrame({"cause": cause, "effect": effect})

    result = granger_causality(df, cause_col="cause", effect_col="effect", max_lag=3)

    assert "error" not in result
    assert result["significant_at_5pct"] is True


def test_no_change_baseline_predicts_zero_return():
    from model_validation import no_change_baseline_forecast
    test = pd.DataFrame({"r": [3.0, -4.0]})
    result = no_change_baseline_forecast(test, "r")
    assert result["rmse"] == pytest.approx(3.5355, abs=1e-3)


def test_compare_to_baselines_uses_no_change_as_primary():
    from model_validation import compare_to_baselines
    train = pd.DataFrame({"r": [1.0, -1.0, 2.0]})
    test = pd.DataFrame({"r": [1.0, -1.0]})
    result = compare_to_baselines(0.5, train, test, "r")
    assert result["baseline_rmse"] == pytest.approx(1.0)
    assert result["beats_baseline"] is True
    assert result["improvement_pct"] == pytest.approx(50.0)
    assert result["persistence_baseline_rmse"] > result["baseline_rmse"]
