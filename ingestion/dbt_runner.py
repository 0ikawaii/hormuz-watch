import os
import subprocess
from pathlib import Path

from loguru import logger

DBT_DIR = Path(__file__).parent.parent / "dbt"
PROFILES_PATH = Path(os.getenv("DBT_PROFILES_DIR", str(DBT_DIR))) / "profiles.yml"


def is_configured() -> bool:
    return bool(os.getenv("SUPABASE_DB_HOST")) and PROFILES_PATH.exists()


def _run_dbt_command(args: list) -> bool:
    logger.info(f"[dbt] Running: {' '.join(args)}")
    result = subprocess.run(
        args, cwd=str(DBT_DIR),
        env={**os.environ, "DBT_PROFILES_DIR": str(DBT_DIR)},
        capture_output=True, text=True,
    )
    if result.stdout:
        logger.info(result.stdout[-3000:])
    if result.returncode != 0:
        if result.stderr:
            logger.error(result.stderr[-3000:])
        return False
    return True


def run_dbt() -> dict:
    if not is_configured():
        logger.info("[dbt] SUPABASE_DB_HOST not set or dbt/profiles.yml missing — "
                    "skipping warehouse build (see dbt/profiles.yml.example to configure)")
        return {"skipped": True}

    for args in (["dbt", "deps"], ["dbt", "run"], ["dbt", "test"]):
        if not _run_dbt_command(args):
            raise RuntimeError(f"'{' '.join(args)}' failed — see log output above")

    return {"skipped": False}


if __name__ == "__main__":
    run_dbt()
