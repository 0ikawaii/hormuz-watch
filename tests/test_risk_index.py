import numpy as np
import pandas as pd
import pytest

from risk_index import PRICE_FILL_DAYS, WEIGHTS, build_components, score_components


def _prices(start, days):
    dates = pd.date_range(start, periods=days, freq="D")
    rng = np.random.default_rng(0)
    return pd.DataFrame({"date": dates, "brent_usd": 80 + rng.normal(0, 1, days).cumsum()})


def _gdelt(start, days):
    dates = pd.date_range(start, periods=days, freq="D")
    rng = np.random.default_rng(1)
    return pd.DataFrame({
        "date": dates,
        "article_count": rng.integers(4000, 6000, days),
        "avg_tone": rng.normal(-3, 0.5, days),
    })


def test_days_without_news_use_only_price_components():
    components = build_components(_prices("2026-01-01", 60), _gdelt("2026-02-15", 15))
    scored = score_components(components)
    row = scored[scored["date"] == "2026-02-10"].iloc[0]

    assert np.isnan(row["news_component"])
    assert np.isnan(row["tone_component"])
    price_weights = WEIGHTS["volatility_component"] + WEIGHTS["price_dev_component"]
    expected = (row["volatility_component"] * WEIGHTS["volatility_component"]
                + row["price_dev_component"] * WEIGHTS["price_dev_component"]) / price_weights
    assert row["hri_score"] == pytest.approx(expected, abs=0.01)


def test_price_components_are_not_carried_forward_indefinitely():
    components = build_components(_prices("2026-01-01", 40), _gdelt("2026-01-01", 70))
    last_price_day = pd.Timestamp("2026-02-09")

    within = components[components["date"] == last_price_day + pd.Timedelta(days=PRICE_FILL_DAYS)]
    beyond = components[components["date"] == last_price_day + pd.Timedelta(days=PRICE_FILL_DAYS + 1)]

    assert within["volatility_component"].notna().all()
    assert beyond["volatility_component"].isna().all()
    assert beyond["brent_usd"].isna().all()


def test_score_is_not_capped_when_all_components_are_extreme():
    df = pd.DataFrame({
        "date": pd.date_range("2026-01-01", periods=1),
        "news_component": [100.0],
        "tone_component": [100.0],
        "volatility_component": [100.0],
        "price_dev_component": [100.0],
        "brent_usd": [90.0],
    })
    scored = score_components(df)
    assert scored["hri_score"].iloc[0] == pytest.approx(100.0)
    assert scored["risk_level"].iloc[0] == "Critical"
