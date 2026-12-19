import sys
import uuid
from pathlib import Path
from datetime import datetime
from loguru import logger

sys.path.insert(0, str(Path(__file__).parent))

from eia_collector           import EIACollector
from gdelt_collector         import GDELTCollector
from worldbank_collector     import WorldBankCollector
from fred_collector          import FREDCollector
from newsapi_collector       import NewsAPICollector
from alphavantage_collector  import AlphaVantageCollector
from data_quality            import DataQualityReport
from dag                     import DAG
from alerts                   import send_slack_alert, format_dag_failure_alert
from dbt_runner                import run_dbt

sys.path.insert(0, str(Path(__file__).parent.parent / "genai"))
from daily_briefing import generate_briefing

sys.path.insert(0, str(Path(__file__).parent.parent / "analytics"))
from risk_index      import build_risk_index, save_risk_index
from price_model     import run_full_analysis as run_price_model
from ml_price_model   import run_xgboost_model

from supabase_sync import run as run_supabase_sync


def _risk_index_task():
    df_hri = build_risk_index()
    if df_hri.empty:
        raise RuntimeError("Risk Index build returned no data")
    save_risk_index(df_hri)
    return df_hri


def _price_model_task():
    results = run_price_model()
    if not results:
        raise RuntimeError("Price model produced no results")
    return results


def _ml_price_model_task():
    results = run_xgboost_model()
    if not results:
        raise RuntimeError("ML price model produced no results")
    return results


def _supabase_sync_task():
    ok = run_supabase_sync()
    if not ok:
        raise RuntimeError("Supabase sync completed with one or more table failures — see log above")
    return True


def _dbt_task():
    return run_dbt()


def _daily_briefing_task():
    return generate_briefing()


def run_all():
    start = datetime.now()
    run_id = uuid.uuid4().hex[:12]
    quality_report = DataQualityReport(run_id=run_id)

    logger.info("=" * 60)
    logger.info("  HormuzWatch — Daily Data Pipeline (DAG)")
    logger.info(f"  Started: {start.strftime('%Y-%m-%d %H:%M:%S')}  (run_id={run_id})")
    logger.info("=" * 60)

    eia          = EIACollector(run_id=run_id, quality_report=quality_report)
    gdelt        = GDELTCollector(run_id=run_id, quality_report=quality_report)
    worldbank    = WorldBankCollector(run_id=run_id, quality_report=quality_report)
    fred         = FREDCollector(run_id=run_id, quality_report=quality_report)
    newsapi      = NewsAPICollector(run_id=run_id, quality_report=quality_report)
    alphavantage = AlphaVantageCollector(run_id=run_id, quality_report=quality_report)

    dag = DAG(max_workers=6)

    dag.add_task("eia", eia.run)
    dag.add_task("gdelt", gdelt.run)
    dag.add_task("worldbank", worldbank.run)
    dag.add_task("fred", fred.run)
    dag.add_task("newsapi", newsapi.run)
    dag.add_task("alphavantage", alphavantage.run)

    dag.add_task("risk_index", _risk_index_task, depends_on=["eia", "gdelt"])

    dag.add_task("price_model", _price_model_task, depends_on=["risk_index"])
    dag.add_task("ml_price_model", _ml_price_model_task, depends_on=["risk_index"])

    dag.add_task(
        "supabase_sync", _supabase_sync_task,
        depends_on=["eia", "gdelt", "worldbank", "fred", "newsapi", "alphavantage",
                    "risk_index", "price_model", "ml_price_model"],
        max_retries=0,
    )

    dag.add_task("dbt_warehouse", _dbt_task, depends_on=["supabase_sync"], max_retries=0)

    dag.add_task("daily_briefing", _daily_briefing_task, depends_on=["risk_index"], max_retries=0)

    results, errors, task_states = dag.run()

    quality_summary = quality_report.summary()
    quality_report.save()
    if quality_summary["failed"]:
        logger.warning(f"  Data quality: {quality_summary['failed']} check(s) failed "
                       f"out of {quality_summary['total_checks']} — see data_quality_report.json")

    if errors:
        send_slack_alert(format_dag_failure_alert(run_id, errors))

    elapsed = (datetime.now() - start).seconds
    logger.info("\n" + "=" * 60)
    logger.info(f"  Pipeline complete in {elapsed}s  (run_id={run_id})")
    logger.info(f"  Successful: {list(results.keys())}")
    logger.info(f"  Data quality: {quality_summary['passed']}/{quality_summary['total_checks']} checks passed")
    if errors:
        logger.warning(f"  Errors: {errors}")
    logger.info("=" * 60)

    return results, errors


if __name__ == "__main__":
    run_all()
