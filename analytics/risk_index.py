import sys
from pathlib import Path
import numpy as np
import pandas as pd
from loguru import logger

RAW_DIR       = Path(__file__).parent.parent / "data" / "raw"
PROCESSED_DIR = Path(__file__).parent.parent / "data" / "processed"
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)


def load_gdelt_signal() -> pd.DataFrame:
    p = RAW_DIR / "gdelt_daily_risk_timeline.csv"
    if not p.exists():
        logger.warning("[RiskIndex] GDELT data not found — run ingestion first")
        return pd.DataFrame()

    df = pd.read_csv(p, parse_dates=["date"])
    return df[["date", "article_count", "avg_tone"]]


def load_oil_prices() -> pd.DataFrame:
    p = RAW_DIR / "eia_oil_prices.csv"
    if not p.exists():
        logger.warning("[RiskIndex] EIA price data not found — run ingestion first")
        return pd.DataFrame()

    df = pd.read_csv(p, parse_dates=["date"])
    return df


PRICE_FILL_DAYS = 3


def compute_news_component(df_gdelt: pd.DataFrame) -> pd.Series:
    vol = df_gdelt["article_count"].astype(float)
    rolling_mean = vol.rolling(window=30, min_periods=5).mean()
    rolling_std  = vol.rolling(window=30, min_periods=5).std()

    z = (vol - rolling_mean) / rolling_std.replace(0, np.nan)
    z = z.mask(rolling_std.eq(0) & rolling_mean.notna(), 0)
    z = z.clip(lower=-2, upper=4)

    return ((z + 2) / 6 * 100).clip(0, 100)


def compute_tone_component(df_gdelt: pd.DataFrame) -> pd.Series:
    clipped = df_gdelt["avg_tone"].astype(float).clip(-10, 5)
    return ((5 - clipped) / 15 * 100).clip(0, 100)


def compute_volatility_component(df_prices: pd.DataFrame, price_col: str = "brent_usd") -> pd.Series:
    prices = df_prices[price_col].astype(float)
    returns = prices.pct_change(fill_method=None)
    rolling_vol = returns.rolling(window=7, min_periods=3).std()

    pct_rank = rolling_vol.rank(pct=True)
    return (pct_rank * 100).clip(0, 100)


def compute_price_deviation_component(df_prices: pd.DataFrame, price_col: str = "brent_usd") -> pd.Series:
    prices = df_prices[price_col].astype(float)
    ma90 = prices.rolling(window=90, min_periods=10).mean()
    deviation_pct = (prices - ma90) / ma90 * 100

    clipped = deviation_pct.clip(-15, 15)
    return ((clipped + 15) / 30 * 100).clip(0, 100)


WEIGHTS = {
    "news_component":       0.35,
    "tone_component":       0.25,
    "volatility_component": 0.25,
    "price_dev_component":  0.15,
}


def classify_risk(score: float) -> str:
    if score >= 75:
        return "Critical"
    elif score >= 60:
        return "High"
    elif score >= 40:
        return "Elevated"
    elif score >= 20:
        return "Moderate"
    else:
        return "Low"


def build_components(df_prices: pd.DataFrame, df_gdelt: pd.DataFrame,
                     price_col: str = "brent_usd") -> pd.DataFrame:
    frames = []

    if not df_gdelt.empty:
        g = (df_gdelt.dropna(subset=["date"]).sort_values("date")
             .drop_duplicates(subset="date", keep="last").reset_index(drop=True))
        frames.append(pd.DataFrame({
            "date": g["date"],
            "news_component": compute_news_component(g),
            "tone_component": compute_tone_component(g),
        }))

    if not df_prices.empty and price_col in df_prices.columns:
        p = (df_prices[["date", price_col]].dropna().sort_values("date")
             .drop_duplicates(subset="date", keep="last").reset_index(drop=True))
        if not p.empty:
            frames.append(pd.DataFrame({
                "date": p["date"],
                "volatility_component": compute_volatility_component(p, price_col),
                "price_dev_component": compute_price_deviation_component(p, price_col),
                "brent_usd": p[price_col],
            }))

    if not frames:
        return pd.DataFrame()

    df = frames[0]
    for frame in frames[1:]:
        df = pd.merge(df, frame, on="date", how="outer")
    df = df.sort_values("date").reset_index(drop=True)

    for col in WEIGHTS:
        if col not in df.columns:
            df[col] = np.nan
    if "brent_usd" not in df.columns:
        df["brent_usd"] = np.nan

    for col in ("volatility_component", "price_dev_component"):
        df[col] = df[col].ffill(limit=PRICE_FILL_DAYS)

    return df


def score_components(df: pd.DataFrame) -> pd.DataFrame:
    weights = pd.Series(WEIGHTS)
    comps = df[list(WEIGHTS)].astype(float)
    available_weight = comps.notna().mul(weights).sum(axis=1)

    df = df.copy()
    df["hri_score"] = (comps.fillna(0).mul(weights).sum(axis=1)
                       / available_weight.replace(0, np.nan)).round(2)
    df = df.dropna(subset=["hri_score"]).reset_index(drop=True)
    df["risk_level"] = df["hri_score"].apply(classify_risk)
    return df[["date", *WEIGHTS, "hri_score", "risk_level", "brent_usd"]]


def build_risk_index() -> pd.DataFrame:
    logger.info("[RiskIndex] Building Hormuz Risk Index...")

    df_gdelt  = load_gdelt_signal()
    df_prices = load_oil_prices()

    if df_gdelt.empty and df_prices.empty:
        logger.error("[RiskIndex] No source data available. Run the ingestion pipeline first.")
        return pd.DataFrame()

    components = build_components(df_prices, df_gdelt)
    if components.empty:
        logger.error("[RiskIndex] No usable components — check your data files")
        return pd.DataFrame()

    df = score_components(components)

    coverage = df[list(WEIGHTS)].notna().mean().round(3).to_dict()
    logger.info(f"[RiskIndex] Share of days each component is available: {coverage}")

    logger.success(f"[RiskIndex] Built {len(df)} days of HRI scores")
    logger.info(f"[RiskIndex] Latest score: {df['hri_score'].iloc[-1]:.1f} "
               f"({df['risk_level'].iloc[-1]})")

    return df


def save_risk_index(df: pd.DataFrame):
    path = PROCESSED_DIR / "hormuz_risk_index.csv"
    df.to_csv(path, index=False)
    logger.success(f"[RiskIndex] Saved → {path}")


if __name__ == "__main__":
    df_hri = build_risk_index()
    if not df_hri.empty:
        save_risk_index(df_hri)

        print("\n" + "=" * 50)
        print("HORMUZ RISK INDEX — Latest 10 days")
        print("=" * 50)
        cols = ["date", "hri_score", "risk_level"]
        print(df_hri[cols].tail(10).to_string(index=False))
