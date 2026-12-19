import os
import sys
import time
from pathlib import Path

import schedule
from loguru import logger

sys.path.insert(0, str(Path(__file__).parent))
from run_pipeline import run_all

SCHEDULE_TIME_UTC = os.getenv("PIPELINE_SCHEDULE_UTC", "06:00")


def job():
    logger.info(f"[Scheduler] Triggering pipeline run")
    try:
        run_all()
    except Exception as e:
        logger.error(f"[Scheduler] Pipeline run failed: {e}")


if __name__ == "__main__":
    logger.info(f"[Scheduler] Starting — daily run at {SCHEDULE_TIME_UTC} UTC. Running once now.")
    job()
    schedule.every().day.at(SCHEDULE_TIME_UTC).do(job)
    while True:
        schedule.run_pending()
        time.sleep(30)
