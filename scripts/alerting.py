"""
alerting.py — Shared SNS publish wrapper with dead-letter fallback.

A raw sns.publish() call that raises (throttling, bad topic ARN, network
blip, IAM drift) previously just propagated a stack trace into whatever
logs happened to be watched at the time — the alert itself was gone with
no record it was ever attempted. This wraps every publish call: on
failure, the alert is appended to a local JSON Lines dead-letter file
instead of being lost, and the exception is swallowed (logged, not
re-raised) so a transient SNS failure can't take down the reconciliation
run that was trying to report a real finding.
"""

import json
import logging
import os
from datetime import datetime, timezone

from scripts.metrics import record_deadletter_alert

log = logging.getLogger("alerting")


def publish_with_deadletter(
    sns_client, topic_arn: str, subject: str, message: str, log_dir: str
) -> bool:
    """
    Attempts sns.publish(). On success, returns True. On failure, logs the
    error, appends the failed alert to {log_dir}/deadletter_alerts.jsonl,
    and returns False rather than raising — callers can check the return
    value if they need to react, but a dead SNS topic should never crash
    a reconciliation/remediation/ingest run that's mid-way through
    reporting real findings.
    """
    try:
        sns_client.publish(TopicArn=topic_arn, Subject=subject, Message=message)
        return True
    except Exception as e:
        log.error(f"SNS publish failed for topic {topic_arn}: {e}")
        _write_deadletter(topic_arn, subject, message, str(e), log_dir)
        return False


def _write_deadletter(topic_arn: str, subject: str, message: str, error: str, log_dir: str):
    # Metrics are observability, not part of this function's contract — a
    # bug here must never affect whether the dead-letter file itself gets
    # written.
    try:
        record_deadletter_alert()
    except Exception as metrics_err:
        log.error(f"Metrics recording failed (non-fatal): {metrics_err}")

    os.makedirs(log_dir, exist_ok=True)
    deadletter_path = os.path.join(log_dir, "deadletter_alerts.jsonl")
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "topic_arn": topic_arn,
        "subject": subject,
        "message": message,
        "error": error,
    }
    try:
        with open(deadletter_path, "a") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception as write_err:
        # If we can't even write the dead-letter file, this is the last
        # resort — log loudly, there's nowhere else for this to go.
        log.critical(
            f"DEAD-LETTER WRITE FAILED — alert lost entirely: {entry}. "
            f"Write error: {write_err}"
        )
