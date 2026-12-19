import io
import sys
import time
import zipfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import numpy as np
from loguru import logger
from base_collector import BaseCollector


HORMUZ_COUNTRIES_CAMEO = ["IRN", "ARE", "OMN", "SAU", "QAT", "KWT", "IRQ", "BHR"]

HORMUZ_COUNTRIES_FIPS = ["IR", "AE", "MU", "SA", "QA", "KU", "IZ", "BA"]

EVENT_CSV_COLUMNS = {
    0:  "event_id",
    7:  "actor1_country",
    12: "actor1_type",
    17: "actor2_country",
    26: "event_code",
    34: "avg_tone",
    50: "action_geo",
    51: "action_country",
    53: "lat",
    54: "lon",
}

OUTPUT_EVENT_COLUMNS = [
    "event_id", "actor1_country", "actor1_type", "actor2_country", "event_code",
    "lat", "lon", "action_country", "action_geo", "avg_tone", "date",
]

RAW_DIR = Path(__file__).parent.parent / "data" / "raw"
TIMELINE_FILE = "gdelt_daily_risk_timeline.csv"
EVENTS_FILE = "gdelt_hormuz_events.csv"

EVENT_WINDOW_DAYS = 30
MAX_EVENTS_KEPT = 5000
REFRESH_RECENT_DAYS = 2


def filter_hormuz_events(df: pd.DataFrame) -> pd.DataFrame:
    mask = (
        df["actor1_country"].isin(HORMUZ_COUNTRIES_CAMEO) |
        df["actor2_country"].isin(HORMUZ_COUNTRIES_CAMEO) |
        df["action_country"].isin(HORMUZ_COUNTRIES_FIPS)
    )
    return df[mask].copy()


def add_risk_signal(df_timeline: pd.DataFrame) -> pd.DataFrame:
    df = df_timeline.sort_values("date").reset_index(drop=True).copy()
    tone = df["avg_tone"].fillna(df["avg_tone"].mean())

    vol_max = df["article_count"].max() or 1
    tone_min = tone.min()
    tone_range = (tone.max() - tone_min) or 1

    vol_norm = df["article_count"] / vol_max
    tone_inv = 1 - (tone - tone_min) / tone_range
    df["risk_signal"] = (0.6 * vol_norm + 0.4 * tone_inv).round(4)
    return df[["date", "article_count", "avg_tone", "risk_signal"]]


class GDELTCollector(BaseCollector):

    source_name = "GDELT"
    max_retries = 2
    retry_delay = 5

    GKG_API = "https://api.gdeltproject.org/api/v2/doc/doc"

    EVENTS_CSV_URL = "https://data.gdeltproject.org/events/{date}.export.CSV.zip"

    def __init__(self, run_id: str = None, quality_report=None, max_workers: int = 6):
        super().__init__(run_id=run_id, quality_report=quality_report)
        self.max_workers = max_workers

    def download_daily_events(self, date_str: str) -> pd.DataFrame:
        url = self.EVENTS_CSV_URL.format(date=date_str)
        last_error = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = urllib.request.urlopen(url, timeout=60)
                z = zipfile.ZipFile(io.BytesIO(resp.read()))
                csv_name = z.namelist()[0]

                df = pd.read_csv(
                    z.open(csv_name),
                    sep="\t",
                    header=None,
                    usecols=list(EVENT_CSV_COLUMNS.keys()),
                    dtype=str,
                    on_bad_lines="skip",
                    quoting=3,
                )
                df = df.rename(columns=EVENT_CSV_COLUMNS)

                df = filter_hormuz_events(df)
                df["avg_tone"] = pd.to_numeric(df["avg_tone"], errors="coerce")
                df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
                df["lon"] = pd.to_numeric(df["lon"], errors="coerce")
                df["date"] = pd.to_datetime(date_str, format="%Y%m%d")
                return df[OUTPUT_EVENT_COLUMNS]
            except Exception as e:
                last_error = e
                if attempt < self.max_retries:
                    time.sleep(self.retry_delay)

        logger.debug(f"[GDELT] {date_str}: could not fetch ({last_error})")
        return None

    def fetch_daily_event_counts(self, days_back: int = 30):
        date_strs = [
            (datetime.utcnow() - timedelta(days=d)).strftime("%Y%m%d")
            for d in range(1, days_back + 1)
        ]
        logger.info(f"[GDELT] Building daily risk timeline from raw CSV exports "
                   f"(last {days_back} days)...")
        return self._build_timeline_for_dates(date_strs)

    def fetch_daily_event_counts_range(self, start_date: str, end_date: str, keep_events_since=None):
        date_strs = pd.date_range(start_date, end_date).strftime("%Y%m%d").tolist()
        logger.info(f"[GDELT] Building daily risk timeline for {start_date}..{end_date} "
                   f"({len(date_strs)} days)...")
        return self._build_timeline_for_dates(date_strs, keep_events_since=keep_events_since)

    def _summarise_day(self, date_str: str, keep_events_since):
        df_day = self.download_daily_events(date_str)
        if df_day is None:
            return None, None
        day = pd.to_datetime(date_str, format="%Y%m%d")
        summary = {
            "date":          day,
            "article_count": len(df_day),
            "avg_tone":      df_day["avg_tone"].mean() if len(df_day) else np.nan,
        }
        keep = keep_events_since is None or day >= keep_events_since
        logger.debug(f"[GDELT] {date_str}: {len(df_day)} relevant events")
        return summary, (df_day if keep and not df_day.empty else None)

    def _build_timeline_for_dates(self, date_strs: list, keep_events_since=None):
        daily_summary = []
        all_events = []
        failed = []

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            results = pool.map(lambda d: (d, self._summarise_day(d, keep_events_since)), date_strs)
            for i, (date_str, (summary, events)) in enumerate(results, start=1):
                if summary is None:
                    failed.append(date_str)
                else:
                    daily_summary.append(summary)
                if events is not None:
                    all_events.append(events)
                if i % 50 == 0:
                    logger.info(f"[GDELT] {i}/{len(date_strs)} days processed")

        if failed:
            logger.warning(f"[GDELT] {len(failed)} day(s) could not be downloaded and were left out "
                           f"of the timeline: {failed[:10]}{' ...' if len(failed) > 10 else ''}")

        if not daily_summary:
            return pd.DataFrame(), pd.DataFrame()

        df_timeline = add_risk_signal(pd.DataFrame(daily_summary))
        df_events = pd.concat(all_events, ignore_index=True) if all_events else pd.DataFrame()

        logger.success(f"[GDELT] Daily timeline: {len(df_timeline)} days, "
                       f"{len(df_events)} relevant events kept")
        return df_timeline, df_events

    def load_existing_timeline(self) -> pd.DataFrame:
        path = RAW_DIR / TIMELINE_FILE
        if not path.exists():
            return pd.DataFrame()
        df = pd.read_csv(path, parse_dates=["date"])
        return df[["date", "article_count", "avg_tone"]]

    def load_existing_events(self) -> pd.DataFrame:
        path = RAW_DIR / EVENTS_FILE
        if not path.exists():
            return pd.DataFrame()
        df = pd.read_csv(path, parse_dates=["date"], dtype={"event_id": str})
        if not set(OUTPUT_EVENT_COLUMNS).issubset(df.columns):
            return pd.DataFrame()
        return df[OUTPUT_EVENT_COLUMNS]

    def merge_timeline(self, existing: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
        frames = [f[["date", "article_count", "avg_tone"]] for f in (existing, new) if not f.empty]
        if not frames:
            return pd.DataFrame()
        merged = pd.concat(frames, ignore_index=True)
        merged = merged.drop_duplicates(subset="date", keep="last")
        return add_risk_signal(merged)

    def merge_events(self, existing: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
        frames = [f for f in (existing, new) if not f.empty]
        if not frames:
            return pd.DataFrame()
        merged = pd.concat(frames, ignore_index=True)
        merged["event_id"] = merged["event_id"].astype(str)
        merged = merged.drop_duplicates(subset="event_id", keep="last")
        cutoff = pd.Timestamp(datetime.utcnow().date()) - pd.Timedelta(days=EVENT_WINDOW_DAYS)
        merged = merged[merged["date"] >= cutoff]
        return merged.sort_values("date", ascending=False).head(MAX_EVENTS_KEPT)

    def dates_to_fetch(self, existing: pd.DataFrame, start_date: str = None) -> list:
        yesterday = datetime.utcnow().date() - timedelta(days=1)
        if start_date:
            start = pd.Timestamp(start_date).date()
        else:
            start = yesterday - timedelta(days=EVENT_WINDOW_DAYS - 1)
        wanted = pd.date_range(start, yesterday)
        have = set(existing["date"].dt.normalize()) if not existing.empty else set()
        refresh_from = pd.Timestamp(yesterday - timedelta(days=REFRESH_RECENT_DAYS - 1))
        return [d.strftime("%Y%m%d") for d in wanted if d not in have or d >= refresh_from]

    def update_timeline(self, start_date: str = None) -> dict:
        existing_timeline = self.load_existing_timeline()
        date_strs = self.dates_to_fetch(existing_timeline, start_date=start_date)
        logger.info(f"[GDELT] {len(existing_timeline)} days already on file; "
                    f"fetching {len(date_strs)} day(s)")

        events_since = pd.Timestamp(datetime.utcnow().date()) - pd.Timedelta(days=EVENT_WINDOW_DAYS)
        new_timeline, new_events = (
            self._build_timeline_for_dates(date_strs, keep_events_since=events_since)
            if date_strs else (pd.DataFrame(), pd.DataFrame())
        )

        results = {}
        timeline = self.merge_timeline(existing_timeline, new_timeline)
        if not timeline.empty:
            self.save_csv(timeline, TIMELINE_FILE)
            results["risk_timeline"] = timeline

        events = self.merge_events(self.load_existing_events(), new_events)
        if not events.empty:
            self.save_csv(events, EVENTS_FILE)
            results["events"] = events
        return results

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

    def run(self, start_date: str = None, include_news: bool = True):
        logger.info("=" * 50)
        logger.info("[GDELT] Starting full data collection run")
        logger.info("=" * 50)

        news_path = RAW_DIR / "gdelt_hormuz_news.csv"
        if news_path.exists():
            try:
                existing = pd.read_csv(news_path, nrows=1)
                if "title" not in existing.columns:
                    news_path.unlink()
                    logger.info("[GDELT] Removed stale gdelt_hormuz_news.csv "
                               "(old wrong-schema file from a previous version)")
            except Exception:
                pass

        results = self.update_timeline(start_date=start_date)

        if include_news:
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
    if len(sys.argv) >= 3 and sys.argv[1] == "--backfill":
        collector.run(start_date=sys.argv[2], include_news=False)
    else:
        collector.run()
