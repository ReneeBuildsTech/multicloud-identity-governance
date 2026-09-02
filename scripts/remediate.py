"""
remediate.py — Acts on findings from diff.py according to a fixed risk
mapping (see BUILD_LOG.md / project docs for rationale):

  INACTIVE_CREDENTIAL  -> AUTO-remediate (delete the already-inactive key)
  MISSING_MFA          -> ALERT only (can't safely automate MFA enrollment)
  ORPHANED_ACCOUNT     -> ALERT only (deletion requires human judgment)
  GCP_SA_KEY_SPRAWL    -> ALERT only (unclear blast radius without review)
  IDENTITY_MAP_DRIFT   -> ALERT only (a stale/missing mapping entry needs a
                          human to correct config/identity_map.json — the
                          engine won't guess at the correct mapping)

ADR-007 circuit breaker: if a single run would auto-remediate more than
CIRCUIT_BREAKER_THRESHOLD findings, ALL auto-remediation for that run is
halted and a CIRCUIT_BREAKER_TRIPPED alert fires instead. Alert-only
findings are still reported regardless of the breaker state.
"""

import logging
import boto3

from scripts.config import config
from scripts.clients.aws_client import AWSClient
from scripts.ledger import Ledger
from scripts.alerting import publish_with_deadletter
from scripts.metrics import record_remediation_action, push_metrics

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("remediate")

AUTO_REMEDIATE_TYPES = {"INACTIVE_CREDENTIAL"}
ALERT_ONLY_TYPES = {"MISSING_MFA", "ORPHANED_ACCOUNT", "GCP_SA_KEY_SPRAWL", "IDENTITY_MAP_DRIFT"}


def _record_action_safely(finding_type: str, outcome: str) -> None:
    # Metrics are observability, not part of remediate()'s contract — a bug
    # here must never affect a real remediation/alert outcome.
    try:
        record_remediation_action(finding_type, outcome)
    except Exception as metrics_err:
        log.error(f"Metrics recording failed (non-fatal): {metrics_err}")


class RemediationEngine:
    def __init__(self):
        self.aws_client = AWSClient(region=config.aws_region)
        self.sns = boto3.client("sns", region_name=config.aws_region)
        self.threshold = int(config.circuit_breaker_threshold)

    def _send_alert(self, topic_arn: str, subject: str, message: str):
        publish_with_deadletter(
            self.sns, topic_arn, subject, message, log_dir=config.log_dir
        )

    def _remediate_inactive_credential(self, finding: dict) -> bool:
        """Deletes an already-inactive AWS access key. Returns True on success."""
        aws_iam_user = finding["detail"].get("aws_iam_user")
        if not aws_iam_user:
            log.warning(f"Skipping remediation, no aws_iam_user in finding: {finding}")
            return False

        key_ids = self.aws_client.get_access_key_ids(aws_iam_user)
        if not key_ids:
            log.warning(f"No access keys found for {aws_iam_user}, nothing to delete")
            return False

        for key_id in key_ids:
            self.aws_client.delete_access_key(aws_iam_user, key_id)
            log.info(f"Deleted access key {key_id} for {aws_iam_user}")

        return True

    def remediate(self, findings: list[dict], run_timestamp: str) -> dict:
        """
        Processes a batch of findings. Returns a summary:
        {"auto_remediated": int, "alerted": int, "circuit_breaker_tripped": bool}
        """
        auto_candidates = [f for f in findings if f["finding_type"] in AUTO_REMEDIATE_TYPES]
        alert_candidates = [f for f in findings if f["finding_type"] in ALERT_ONLY_TYPES]

        summary = {"auto_remediated": 0, "alerted": 0, "circuit_breaker_tripped": False}
        ledger = Ledger(db_path=config.db_path)

        # --- Circuit breaker check (ADR-007) ---
        if len(auto_candidates) > self.threshold:
            log.error(
                f"CIRCUIT BREAKER TRIPPED: {len(auto_candidates)} auto-remediation "
                f"candidates exceeds threshold of {self.threshold}"
            )
            self._send_alert(
                topic_arn=config.circuit_breaker_sns_topic_arn,
                subject="CIRCUIT_BREAKER_TRIPPED — MCIG Reconciliation Engine",
                message=(
                    f"Run {run_timestamp} would have auto-remediated "
                    f"{len(auto_candidates)} findings, exceeding the configured "
                    f"threshold of {self.threshold}. All auto-remediation halted "
                    f"for this run. Manual review required."
                ),
            )
            summary["circuit_breaker_tripped"] = True
            for finding_type in {f["finding_type"] for f in auto_candidates}:
                _record_action_safely(finding_type, "circuit_breaker_tripped")
        else:
            for finding in auto_candidates:
                if finding["finding_type"] == "INACTIVE_CREDENTIAL":
                    success = self._remediate_inactive_credential(finding)
                    if success:
                        ledger.mark_remediated(run_timestamp, finding["finding_id"])
                        summary["auto_remediated"] += 1
                        _record_action_safely(finding["finding_type"], "auto_remediated")

        # --- Alert-only findings (always reported, breaker doesn't affect these) ---
        for finding in alert_candidates:
            self._send_alert(
                topic_arn=config.sns_topic_arn,
                subject=f"{finding['finding_type']} — MCIG Reconciliation Engine",
                message=(
                    f"Finding type: {finding['finding_type']}\n"
                    f"Identity: {finding['identity']}\n"
                    f"Detail: {finding['detail']}\n"
                    f"Run: {run_timestamp}\n"
                    f"Action required: manual review — this finding type is not "
                    f"auto-remediated by design."
                ),
            )
            summary["alerted"] += 1
            _record_action_safely(finding["finding_type"], "alert_only")

        try:
            push_metrics("mig_remediate")
        except Exception as metrics_err:
            log.error(f"Metrics push failed (non-fatal): {metrics_err}")

        return summary