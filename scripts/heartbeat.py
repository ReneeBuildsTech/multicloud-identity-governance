"""
heartbeat.py — Meta-monitoring check, run hourly via its own systemd timer.
Fires a RECONCILIATION_STALLED alert if no successful reconciliation run
has completed within HEARTBEAT_MAX_HOURS. This exists specifically to
catch failures the main pipeline can't detect about itself: auth token
expiry, systemd timer misconfiguration, a crashed process, or the host
being off/asleep past the expected run window.
"""

import logging
import sys
import boto3
from datetime import datetime, timezone, timedelta

from scripts.config import config
from scripts.ledger import Ledger

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("heartbeat")


def check_heartbeat() -> dict:
    """
    Returns {"stalled": bool, "last_run": str | None, "hours_since_last_run": float | None}
    """
    ledger = Ledger(db_path=config.db_path)
    all_findings = ledger.get_all_findings()

    if not all_findings:
        log.warning("No reconciliation runs found in ledger at all")
        return {"stalled": True, "last_run": None, "hours_since_last_run": None}

    # get_all_findings() is ordered by run_timestamp DESC, so the first
    # row's run_timestamp is the most recent run
    last_run_str = all_findings[0]["run_timestamp"]
    last_run_dt = datetime.fromisoformat(last_run_str)
    now = datetime.now(timezone.utc)
    hours_since = (now - last_run_dt).total_seconds() / 3600

    max_hours = float(config.heartbeat_max_hours)
    stalled = hours_since > max_hours

    log.info(f"Last successful run: {last_run_str} ({hours_since:.1f} hours ago)")

    return {
        "stalled": stalled,
        "last_run": last_run_str,
        "hours_since_last_run": hours_since,
    }


def send_stalled_alert(hours_since: float, last_run: str):
    sns = boto3.client("sns", region_name=config.aws_region)
    sns.publish(
        TopicArn=config.heartbeat_sns_topic_arn,
        Subject="RECONCILIATION_STALLED — MCIG Reconciliation Engine",
        Message=(
            f"No successful reconciliation run has completed in "
            f"{hours_since:.1f} hours (threshold: {config.heartbeat_max_hours} hours).\n"
            f"Last known successful run: {last_run or 'NEVER'}\n\n"
            f"Possible causes: auth token expiry, systemd timer misconfiguration, "
            f"crashed process, or host offline past the expected run window.\n"
            f"Manual investigation required."
        ),
    )
    log.error(f"RECONCILIATION_STALLED alert sent. Hours since last run: {hours_since:.1f}")


if __name__ == "__main__":
    result = check_heartbeat()
    if result["stalled"]:
        send_stalled_alert(result["hours_since_last_run"] or 0, result["last_run"])
        sys.exit(1)
    else:
        log.info("Heartbeat OK — reconciliation running on schedule")
        sys.exit(0)