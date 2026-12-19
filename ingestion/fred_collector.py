import os
import pandas as pd
from datetime import datetime, timedelta
from loguru import logger
from base_collector import BaseCollector


FRED_SERIES = {
    "DCOILBRENTEU":  "brent_price_usd",
    "DCOILWTICO":    "wti_price_usd",
    "DHHNGSP":       "natgas_henry_hub",
    "WPU0561":       "ppi_crude_petroleum",
    "GEPUCURRENT":   "epu_global",
    "USEPUINDXD":    "epu_us_daily",
    "CPIAUCSL":      "us_cpi",
    "PPIACO":        "ppi_all_commodities",
}

DAILY_SERIES = {"brent_price_usd", "wti_price_usd", "natgas_henry_hub", "epu_us_daily"}

MAX_FFILL_DAYS = {"daily": 7, "monthly": 75}


def ffill_limit(col_name: str) -> int:
    return MAX_FFILL_DAYS["daily" if col_name in DAILY_SERIES else "monthly"]


class FREDCollector(BaseCollector):

    source_name = "FRED"
    BASE_URL = "https://api.stlouisfed.org/fred/series/observations"

    def __init__(self, run_id: str = None, quality_report=None):
        super().__init__(run_id=run_id, quality_report=quality_report)
        self.api_key = os.getenv("FRED_API_KEY")
        if not self.api_key:
            logger.warning("[FRED] FRED_API_KEY not set — get one free at https://fred.stlouisfed.org/docs/api/api_key.html")

    def fetch_series(self, series_id: str, col_name: str,
                     observation_start: str = "2015-01-01") -> pd.DataFrame:
        params = {
            "series_id":         series_id,
            "api_key":           self.api_key,
            "file_type":         "json",
            "observation_start": observation_start,
            "observation_end":   datetime.today().strftime("%Y-%m-%d"),
            "sort_order":        "asc",
        }

        data = self.fetch(self.BASE_URL, params=params)
        if not data or "observations" not in data:
            logger.warning(f"[FRED] No data for {series_id}")
            return pd.DataFrame()

        rows = [
            {"date": obs["date"], col_name: obs["value"]}
            for obs in data["observations"]
            if obs["value"] != "."
        ]

        df = pd.DataFrame(rows)
        df["date"] = pd.to_datetime(df["date"])
        df[col_name] = pd.to_numeric(df[col_name], errors="coerce")
        df = df.dropna().sort_values("date").reset_index(drop=True)

        logger.debug(f"[FRED] {series_id}: {len(df)} observations")
        return df

    def fetch_all(self) -> pd.DataFrame:
        logger.info(f"[FRED] Fetching {len(FRED_SERIES)} series...")

        dfs = []
        for series_id, col_name in FRED_SERIES.items():
            df = self.fetch_series(series_id, col_name)
            if not df.empty:
                dfs.append(df)

        if not dfs:
            return pd.DataFrame()

        merged = dfs[0]
        for df in dfs[1:]:
            merged = pd.merge(merged, df, on="date", how="outer")

        merged = merged.sort_values("date").reset_index(drop=True)

        merged = merged.set_index("date").resample("D").last()
        for col in merged.columns:
            merged[col] = merged[col].ffill(limit=ffill_limit(col))
        merged = merged.reset_index()

        logger.success(f"[FRED] Merged: {len(merged)} daily rows, {len(merged.columns)} columns")
        return merged

    def run(self):
        logger.info("=" * 50)
        logger.info("[FRED] Starting full data collection run")
        logger.info("=" * 50)

        df = self.fetch_all()
        if not df.empty:
            self.save_csv(df, "fred_economic_indicators.csv")

        logger.info("[FRED] Run complete")
        return {"indicators": df}


if __name__ == "__main__":
    collector = FREDCollector()
    collector.run()
