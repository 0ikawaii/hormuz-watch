import pandas as pd

from fred_collector import FRED_SERIES, ffill_limit
from gdelt_collector import filter_hormuz_events


def test_gdelt_filter_uses_correct_country_codes():
    df = pd.DataFrame({
        "actor1_country": ["OMN", "KWT", None, None, "USA", "OMA"],
        "actor2_country": [None, None, "BHR", None, "GBR", None],
        "action_country": [None, None, None, "MU", "US", None],
    })
    kept = filter_hormuz_events(df)
    assert list(kept.index) == [0, 1, 2, 3]


def test_fred_uses_live_crude_ppi_series_and_limits_forward_fill():
    assert "PPIFGS" not in FRED_SERIES
    assert FRED_SERIES["WPU0561"] == "ppi_crude_petroleum"
    assert ffill_limit("brent_price_usd") < ffill_limit("us_cpi")
