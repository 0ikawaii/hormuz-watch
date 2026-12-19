import io
import time
import zipfile
import urllib.request
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from loguru import logger
from base_collector import BaseCollector


HORMUZ_COUNTRIES = ["IRN", "ARE", "OMA", "SAU", "QAT", "KUW", "IRQ", "BAH"]

EVENT_CSV_COLUMNS = {
    0:  "event_id",
    5:  "actor1_country",
    6:  "actor1_type",
    7:  "actor2_country",
    15: "event_code",
    26: "lat",
    27: "lon",
    30: "action_country",
    31: "action_geo",
    34: "avg_tone",
}


class GDELTCollector(BaseCollector):

    source_name = "GDELT"
    max_retries = 2
    retry_delay = 5

    GKG_API = "https://api.gdeltproject.org/api/v2/doc/doc"

    EVENTS_CSV_URL = "http://data.gdeltproject.org/events/{date}.export.CSV.zip"

    def __init__(self, run_id: str = None, quality_report=None):
        super().__init__(run_id=run_id, quality_report=quality_report)

    def download_daily_events(self, date_str: str) -> pd.DataFrame:
        url = self.EVENTS_CSV_URL.format(date=date_str)
        try:
            resp = urllib.request.urlopen(url, timeout=30)
            z = zipfile.ZipFile(io.BytesIO(resp.read()))
            csv_name = z.namelist()[0]

            df = pd.read_csv(
                z.open(csv_name),
                sep="\t",
                header=None,
                usecols=list(EVENT_CSV_COLUMNS.keys()),
                names=list(EVENT_CSV_COLUMNS.values()),
                dtype=str,
                on_bad_lines="skip",
            )

            mask = (
                df["actor1_country"].isin(HORMUZ_COUNTRIES) |
                df["actor2_country"].isin(HORMUZ_COUNTRIES) |
                df["action_country"].isin(HORMUZ_COUNTRIES)
            )
            df = df[mask].copy()
            df["avg_tone"] = pd.to_numeric(df["avg_tone"], errors="coerce")
            df["date"] = pd.to_datetime(date_str, format="%Y%m%d")
            return df

        except Exception as e:
            logger.debug(f"[GDELT] {date_str}: could not fetch ({e})")
            return pd.DataFrame()

    def fetch_daily_event_counts(self, days_back: int = 30):
        date_strs = [
            (datetime.utcnow() - timedelta(days=d)).strftime("%Y%m%d")
            for d in range(1, days_back + 1)
        ]
        logger.info(f"[GDELT] Building daily risk timeline from raw CSV exports "
                   f"(last {days_back} days)...")
        return self._build_timeline_for_dates(date_strs)

    def fetch_daily_event_counts_range(self, start_date: str, end_date: str):
        date_strs = pd.date_range(start_date, end_date).strftime("%Y%m%d").tolist()
        logger.info(f"[GDELT] Building daily risk timeline for {start_date}..{end_date} "
                   f"({len(date_strs)} days)...")
        return self._build_timeline_for_dates(date_strs)

    def _build_timeline_for_dates(self, date_strs: list):
        all_events = []
        daily_summary = []

        for date_str in date_strs:
            df_day = self.download_daily_events(date_str)

            if not df_day.empty:
                all_events.append(df_day)
                daily_summary.append({
                    "date":          df_day["date"].iloc[0],
                    "article_count": len(df_day),
                    "avg_tone":      df_day["avg_tone"].mean(),
                })
            else:
                daily_summary.append({
                    "date":          pd.to_datetime(date_str, format="%Y%m%d"),
                    "article_count": 0,
                    "avg_tone":       np.nan,
                })

            logger.debug(f"[GDELT] {date_str}: {len(df_day)} relevant events")

        if not daily_summary:
            return pd.DataFrame(), pd.DataFrame()

        df_timeline = pd.DataFrame(daily_summary).sort_values("date").reset_index(drop=True)
        df_timeline["avg_tone"] = df_timeline["avg_tone"].fillna(0)

        vol_max = df_timeline["article_count"].max() or 1
        tone_min = df_timeline["avg_tone"].min()
        tone_range = (df_timeline["avg_tone"].max() - tone_min) or 1

        df_timeline["vol_norm"]  = df_timeline["article_count"] / vol_max
        df_timeline["tone_norm"] = (df_timeline["avg_tone"] - tone_min) / tone_range
        df_timeline["tone_inv"]  = 1 - df_timeline["tone_norm"]
        df_timeline["risk_signal"] = (
            0.6 * df_timeline["vol_norm"] + 0.4 * df_timeline["tone_inv"]
        ).round(4)

        df_timeline = df_timeline[["date", "article_count", "avg_tone", "risk_signal"]]

        df_events = pd.concat(all_events, ignore_index=True) if all_events else pd.DataFrame()

        logger.success(f"[GDELT] Daily timeline: {len(df_timeline)} days, "
                       f"{len(df_events)} total relevant events")
        return df_timeline, df_events

    def fetch_hormuz_news(self, days_back: int = 14, max_records: int = 100) -> pd.DataFrame:
        logger.info(f"[GDELT] Attempting to fetch news article list (best-effort)...")

        end_dt   = datetime.utcnow()
        start_dt = end_dt - timedelta(days=days_back)

        params = {
            "query":    '"Strait of Hormuz" OR "Iran oil" OR "Persian Gulf tanker"',
            "mode":     "artlist",
            "maxrecords": max_records,
            "startdatetime": start_dt.strftime("%Y%m%d%H%M%S"),
            "enddatetime":   end_dt.strftime("%Y%m%d%H%M%S"),
            "sort":     "DateDesc",
            "format":   "json",
        }

        data = self.fetch(self.GKG_API, params=params)
        if not data or "articles" not in data or not data["articles"]:
            logger.info("[GDELT] News article API unavailable right now (rate-limited) — "
                       "skipping. Risk timeline (the important part) does not depend on this.")
            return pd.DataFrame()

        rows = []
        for art in data["articles"]:
            rows.append({
                "date":    pd.to_datetime(art.get("seendate", ""), format="%Y%m%dT%H%M%SZ", errors="coerce"),
                "title":   art.get("title", ""),
                "url":     art.get("url", ""),
                "domain":  art.get("domain", ""),
                "tone":    float(art.get("tone", 0)),
                "language": art.get("language", ""),
            })

        df = pd.DataFrame(rows).dropna(subset=["date"])
        logger.success(f"[GDELT] News articles: {len(df)} records")
        return df.sort_values("date")

    def run(self):
        logger.info("=" * 50)
        logger.info("[GDELT] Starting full data collection run")
        logger.info("=" * 50)

        results = {}

        from pathlib import Path
        news_path = Path(__file__).parent.parent / "data" / "raw" / "gdelt_hormuz_news.csv"
        if news_path.exists():
            try:
                existing = pd.read_csv(news_path, nrows=1)
                if "title" not in existing.columns:
                    news_path.unlink()
                    logger.info("[GDELT] Removed stale gdelt_hormuz_news.csv "
                               "(old wrong-schema file from a previous version)")
            except Exception:
                pass

        df_timeline, df_events = self.fetch_daily_event_counts(days_back=30)
        if not df_timeline.empty:
            self.save_csv(df_timeline, "gdelt_daily_risk_timeline.csv")
            results["risk_timeline"] = df_timeline

        if not df_events.empty:
            df_events_out = df_events.sort_values("date", ascending=False).head(5000)
            self.save_csv(df_events_out, "gdelt_hormuz_events.csv")
            results["events"] = df_events_out

        time.sleep(2)

        df_news = self.fetch_hormuz_news(days_back=14)
        if not df_news.empty:
            self.save_csv(df_news, "gdelt_hormuz_news.csv")
            results["news"] = df_news
        else:
            logger.info("[GDELT] No news article file created this run "
                       "(doc API unavailable) — dashboard will show 'no data' "
                       "for the News Feed page, which is expected.")

        logger.info(f"[GDELT] Run complete. Collected: {list(results.keys())}")
        return results


if __name__ == "__main__":
    collector = GDELTCollector()
    collector.run()
