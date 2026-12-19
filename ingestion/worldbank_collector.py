import time
import pandas as pd
from loguru import logger
from base_collector import BaseCollector


COUNTRIES = {
    "SA": "Saudi Arabia",
    "IR": "Iran",
    "AE": "United Arab Emirates",
    "IQ": "Iraq",
    "KW": "Kuwait",
    "QA": "Qatar",
    "OM": "Oman",
    "BH": "Bahrain",
    "JP": "Japan",
    "KR": "South Korea",
    "IN": "India",
    "CN": "China",
    "DE": "Germany",
    "IT": "Italy",
    "FR": "France",
    "SG": "Singapore",
    "PK": "Pakistan",
    "TH": "Thailand",
}

INDICATORS = {
    "NY.GDP.MKTP.CD":     "gdp_usd",
    "NY.GDP.MKTP.KD.ZG":  "gdp_growth_pct",
    "FP.CPI.TOTL.ZG":     "inflation_pct",
    "EG.IMP.CONS.ZS":     "energy_imports_pct",
    "BN.CAB.XOKA.GD.ZS":  "current_account_pct",
    "NY.GDP.PETR.RT.ZS":  "oil_rents_pct_gdp",
    "TM.VAL.FUEL.ZS.UN":  "fuel_imports_pct",
    "TX.VAL.FUEL.ZS.UN":  "fuel_exports_pct",
}


class WorldBankCollector(BaseCollector):

    source_name = "WorldBank"
    BASE_URL = "https://api.worldbank.org/v2"

    def __init__(self, run_id: str = None, quality_report=None):
        super().__init__(run_id=run_id, quality_report=quality_report)

    def fetch_indicator(self, indicator_code: str, col_name: str,
                        countries: list = None, year_start: int = 2000) -> pd.DataFrame:
        if countries is None:
            countries = list(COUNTRIES.keys())

        country_str = ";".join(countries)
        url = f"{self.BASE_URL}/country/{country_str}/indicator/{indicator_code}"
        params = {
            "format":   "json",
            "per_page": 1000,
            "mrv":      24,
            "date":     f"{year_start}:2024",
        }

        data = self.fetch(url, params=params)
        if not data or len(data) < 2:
            logger.warning(f"[WorldBank] No data for indicator {indicator_code}")
            return pd.DataFrame()

        records = data[1]
        if not records:
            return pd.DataFrame()

        rows = []
        for r in records:
            if r.get("value") is None:
                continue
            rows.append({
                "country_code": r["countryiso3code"],
                "country_name": r["country"]["value"],
                "year":         int(r["date"]),
                col_name:       float(r["value"]),
            })

        df = pd.DataFrame(rows)
        logger.debug(f"[WorldBank] {indicator_code} → {len(df)} data points")
        return df

    def fetch_all_indicators(self) -> pd.DataFrame:
        logger.info(f"[WorldBank] Fetching {len(INDICATORS)} indicators for {len(COUNTRIES)} countries...")

        dfs = []
        for code, col in INDICATORS.items():
            df = self.fetch_indicator(code, col)
            if not df.empty:
                dfs.append(df)
            time.sleep(0.5)

        if not dfs:
            logger.error("[WorldBank] No data collected")
            return pd.DataFrame()

        merged = dfs[0]
        for df in dfs[1:]:
            merged = pd.merge(
                merged, df,
                on=["country_code", "country_name", "year"],
                how="outer"
            )

        merged = merged.sort_values(["country_name", "year"]).reset_index(drop=True)
        logger.success(f"[WorldBank] Merged dataset: {len(merged)} rows, {merged.columns.tolist()}")
        return merged

    def compute_hormuz_dependency_score(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()

        for col in ["energy_imports_pct", "fuel_imports_pct"]:
            if col in df.columns:
                col_min = df[col].min()
                col_max = df[col].max()
                rng = col_max - col_min or 1
                df[f"{col}_norm"] = (df[col] - col_min) / rng

        if "current_account_pct" in df.columns:
            ca_min = df["current_account_pct"].min()
            ca_max = df["current_account_pct"].max()
            rng = ca_max - ca_min or 1
            df["ca_vulnerability"] = 1 - (df["current_account_pct"] - ca_min) / rng

        score_cols = []
        weights    = []

        if "energy_imports_pct_norm" in df.columns:
            score_cols.append("energy_imports_pct_norm")
            weights.append(0.4)

        if "fuel_imports_pct_norm" in df.columns:
            score_cols.append("fuel_imports_pct_norm")
            weights.append(0.4)

        if "ca_vulnerability" in df.columns:
            score_cols.append("ca_vulnerability")
            weights.append(0.2)

        if score_cols:
            df["hormuz_dependency_score"] = sum(
                df[col] * w for col, w in zip(score_cols, weights)
            ).round(4)

        scratch_cols = ["energy_imports_pct_norm", "fuel_imports_pct_norm", "ca_vulnerability"]
        df = df.drop(columns=[c for c in scratch_cols if c in df.columns])

        return df

    def run(self):
        logger.info("=" * 50)
        logger.info("[WorldBank] Starting full data collection run")
        logger.info("=" * 50)

        df = self.fetch_all_indicators()

        if df.empty:
            logger.error("[WorldBank] No data to save")
            return {}

        df = self.compute_hormuz_dependency_score(df)

        self.save_csv(df, "worldbank_country_indicators.csv")

        if "hormuz_dependency_score" in df.columns:
            df_valid = df.dropna(subset=["hormuz_dependency_score"])
        else:
            df_valid = pd.DataFrame()

        if not df_valid.empty:
            latest_idx = df_valid.groupby("country_code")["year"].idxmax()
            df_latest = df_valid.loc[latest_idx].copy()
            latest_year = int(df_latest["year"].max())
            logger.info(f"[WorldBank] Latest-per-country data spans years "
                       f"{int(df_latest['year'].min())}-{latest_year}")
        else:
            latest_year = df["year"].max()
            df_latest = df[df["year"] == latest_year].copy()
            logger.warning("[WorldBank] No rows with valid hormuz_dependency_score — "
                          f"falling back to global latest year {latest_year} (may be sparse)")

        self.save_csv(df_latest, f"worldbank_latest_{latest_year}.csv")

        logger.success(f"[WorldBank] Done. Latest year: {latest_year}")
        return {"full": df, "latest": df_latest}


if __name__ == "__main__":
    collector = WorldBankCollector()
    collector.run()
