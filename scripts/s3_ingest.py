"""
s3_ingest.py — Pushes reconciliation findings from the SQLite ledger into
S3 as JSON Lines, partitioned by date for Athena querying (Phase 6).
"""

import json
import logging
import boto3
from datetime import datetime, timezone

from scripts.config import config
from scripts.ledger import Ledger
from scripts.alerting import publish_with_deadletter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("s3_ingest")


class S3Ingest:
    def __init__(self):
        self.s3 = boto3.client("s3", region_name=config.aws_region)
        self.sns = boto3.client("sns", region_name=config.aws_region)
        self.bucket = config.s3_data_lake_bucket
        self.recurrence_threshold = int(config.log_review_recurrence_threshold)
        self.volume_multiplier = float(config.log_review_volume_multiplier)
        self.lookback_runs = int(config.log_review_lookback_runs)

    def ingest_run(self, run_timestamp: str, identity_map: "IdentityMap" = None) -> str:
        """
        Reads all findings for the given run_timestamp from the ledger,
        writes them as JSON Lines, uploads to a date-partitioned S3 key,
        runs an automated review pass over the persisted findings (see
        review_run), then exports to the shared cross-project data lake
        (see export_to_shared_lake, ADR-008) if enabled. Returns the S3
        key written for this project's own bucket.

        identity_map is only needed for the shared export's okta_username
        resolution — pass None to skip that step (e.g. in contexts that
        don't have it handy; the shared export just gets skipped with a
        warning rather than failing the whole ingest).
        """
        ledger = Ledger(db_path=config.db_path)
        findings = ledger.get_findings_for_run(run_timestamp)

        if not findings:
            log.warning(f"No findings found for run {run_timestamp}, nothing to ingest")
            return None

        run_dt = datetime.fromisoformat(run_timestamp)
        year = run_dt.strftime("%Y")
        month = run_dt.strftime("%m")
        day = run_dt.strftime("%d")

        safe_ts = run_timestamp.replace(":", "-")
        s3_key = f"findings/year={year}/month={month}/day={day}/run_{safe_ts}.jsonl"

        jsonl_body = "\n".join(json.dumps(f) for f in findings)

        self.s3.put_object(
            Bucket=self.bucket,
            Key=s3_key,
            Body=jsonl_body.encode("utf-8"),
            ContentType="application/x-ndjson",
        )

        log.info(f"Uploaded {len(findings)} findings to s3://{self.bucket}/{s3_key}")

        self.review_run(run_timestamp, findings, ledger)
        self.export_to_shared_lake(run_timestamp, findings, identity_map)

        return s3_key

    def export_to_shared_lake(
        self, run_timestamp: str, findings: list[dict], identity_map: "IdentityMap" = None
    ) -> str:
        """
        Exports findings into okta-aws-siem-stage2's shared org-siem-logs data lake as a
        separate Glue table (okta_siem_db.mcig_governance_findings — see
        ADR-008), alongside this project's own dedicated bucket. This is a
        downstream copy for cross-project Athena correlation, not the
        system of record — this project's own ledger/bucket stay
        authoritative regardless of whether this export succeeds.

        Each record adds okta_username, resolved from identity_map, since
        okta-aws-siem's Okta event stream joins on the raw Okta username, not this
        project's internal canonical_id. Findings whose identity doesn't
        resolve to a mapped okta_username (e.g. ORPHANED_ACCOUNT findings,
        which by definition often lack one) still export with
        okta_username=null — expected, not an error, and just means that
        particular record isn't joinable against the Okta stream.

        Controlled by SHARED_EXPORT_ENABLED (default true) and
        SHARED_DATA_LAKE_BUCKET — if disabled or unconfigured, this is
        skipped with a log line, not an error, since this export is a
        downstream convenience for cross-project correlation, not a
        requirement for this project's own reconciliation to be correct.
        A failure here is dead-lettered locally rather than raised, for
        the same reason: a shared-catalog outage shouldn't block or fail
        this project's own reconciliation run.
        """
        if not config.shared_export_enabled:
            log.info("Shared data lake export disabled (SHARED_EXPORT_ENABLED=false), skipping")
            return None

        if not config.shared_data_lake_bucket:
            log.warning("SHARED_DATA_LAKE_BUCKET not set, skipping shared export")
            return None

        if identity_map is None:
            log.warning("No identity_map provided, skipping shared export (need it for okta_username resolution)")
            return None

        run_dt = datetime.fromisoformat(run_timestamp)
        year = run_dt.strftime("%Y")
        month = run_dt.strftime("%m")
        day = run_dt.strftime("%d")
        safe_ts = run_timestamp.replace(":", "-")

        s3_key = (
            f"source=mcig_governance/year={year}/month={month}/day={day}/"
            f"run_{safe_ts}.jsonl"
        )

        augmented = []
        for f in findings:
            entry = identity_map.get(f["identity"])
            if entry and entry.get("okta_username"):
                okta_username = entry["okta_username"]
            elif f["finding_type"] == "IDENTITY_MAP_DRIFT" and f["detail"].get("drift_type") == "UNMAPPED_LIVE_USER":
                # For this specific drift case, `identity` IS already the
                # raw live Okta username (see check_identity_map_drift).
                okta_username = f["identity"]
            else:
                okta_username = None

            record = dict(f)
            record["okta_username"] = okta_username
            record["detail"] = json.dumps(f["detail"])
            augmented.append(record)

        jsonl_body = "\n".join(json.dumps(r) for r in augmented)

        try:
            self.s3.put_object(
                Bucket=config.shared_data_lake_bucket,
                Key=s3_key,
                Body=jsonl_body.encode("utf-8"),
                ContentType="application/x-ndjson",
            )
            log.info(
                f"Exported {len(augmented)} findings to shared lake: "
                f"s3://{config.shared_data_lake_bucket}/{s3_key}"
            )
            return s3_key
        except Exception as e:
            log.error(f"Shared data lake export FAILED (not fatal to this run): {e}")
            self._write_export_deadletter(run_timestamp, s3_key, augmented, str(e))
            return None

    def _write_export_deadletter(self, run_timestamp, s3_key, records, error):
        import os
        os.makedirs(config.log_dir, exist_ok=True)
        deadletter_path = os.path.join(config.log_dir, "deadletter_shared_export.jsonl")
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "run_timestamp": run_timestamp,
            "intended_s3_key": s3_key,
            "record_count": len(records),
            "error": error,
        }
        try:
            with open(deadletter_path, "a") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception as write_err:
            log.critical(
                f"DEAD-LETTER WRITE FAILED for shared export — data lost entirely "
                f"for run {run_timestamp}: {write_err}"
            )

    def review_run(
        self, run_timestamp: str, findings: list[dict], ledger: "Ledger" = None
    ) -> dict:
        """
        Automated review pass over this run's findings against ledger
        history — the actual "log review" step, distinct from storage.
        Flags two conditions and fires one SNS alert if either trips:

          RECURRING: a finding_id has appeared, unresolved, in at least
          recurrence_threshold total runs (including this one). A finding
          that keeps reappearing without ever being marked remediated means
          either remediation isn't reaching it (e.g. it's an alert-only
          type nobody has acted on) or the same drift condition keeps
          recurring — either way it's worth a human noticing, distinct from
          the one-off per-finding alert it already got in remediate.py.

          VOLUME_ANOMALY: this run's total finding count is more than
          volume_multiplier times the rolling average of the last 5 prior
          runs. A sudden spike is more likely a bad API response, a config
          drift, or an identity_map.json mapping error than a genuine
          identical-shape spike in real orphaned accounts/inactive keys —
          worth flagging as "check the data before acting on it."

        This runs against the SQLite ledger (not S3/Athena) because it
        needs to run synchronously, once per reconciliation run, without
        an Athena query round-trip — Athena remains the tool for ad hoc
        historical analysis, this is the automated per-run check.

        Bounded to the last `lookback_runs` runs (default 20) rather than
        the ledger's entire history — an unbounded scan gets slower every
        run as the ledger grows over months of scheduled execution, and
        neither check needs data older than a modest rolling window: the
        recurrence check only needs enough runs to exceed
        recurrence_threshold, and the volume check only looks at the last 5.
        """
        if ledger is None:
            ledger = Ledger(db_path=config.db_path)

        review = {"recurring": [], "volume_anomaly": None}

        # --- Recurrence check ---
        finding_ids_this_run = {f["finding_id"] for f in findings}
        for finding_id in finding_ids_this_run:
            occurrences = ledger.get_occurrences_for_finding(finding_id, self.lookback_runs)
            unresolved = [f for f in occurrences if not f["remediated"]]
            if len(unresolved) >= self.recurrence_threshold:
                review["recurring"].append({
                    "finding_id": finding_id,
                    "finding_type": occurrences[0]["finding_type"] if occurrences else "UNKNOWN",
                    "identity": occurrences[0]["identity"] if occurrences else "UNKNOWN",
                    "unresolved_run_count": len(unresolved),
                })

        # --- Volume anomaly check ---
        recent_history = ledger.get_recent_findings(self.lookback_runs)
        counts_by_run = {}
        for f in recent_history:
            counts_by_run[f["run_timestamp"]] = counts_by_run.get(f["run_timestamp"], 0) + 1
        prior_run_timestamps = sorted(ts for ts in counts_by_run if ts != run_timestamp)
        if len(prior_run_timestamps) >= 3:
            recent = prior_run_timestamps[-5:]
            avg_recent = sum(counts_by_run[ts] for ts in recent) / len(recent)
            this_run_count = len(findings)
            if avg_recent > 0 and this_run_count > avg_recent * self.volume_multiplier:
                review["volume_anomaly"] = {
                    "this_run_count": this_run_count,
                    "recent_average": round(avg_recent, 1),
                    "runs_compared": len(recent),
                }

        if review["recurring"] or review["volume_anomaly"]:
            self._send_review_alert(run_timestamp, review)
            log.warning(f"Log review flagged issues for run {run_timestamp}: {review}")
        else:
            log.info(f"Log review clean for run {run_timestamp}")

        return review

    def _send_review_alert(self, run_timestamp: str, review: dict):
        lines = [f"Automated log review flagged issues for run {run_timestamp}."]

        if review["recurring"]:
            lines.append(f"\n{len(review['recurring'])} recurring unresolved finding(s):")
            for r in review["recurring"]:
                lines.append(
                    f"  - [{r['finding_type']}] {r['identity']} "
                    f"(finding_id {r['finding_id']}) unresolved across "
                    f"{r['unresolved_run_count']} runs"
                )

        if review["volume_anomaly"]:
            va = review["volume_anomaly"]
            lines.append(
                f"\nVolume anomaly: this run produced {va['this_run_count']} findings "
                f"vs a {va['runs_compared']}-run rolling average of {va['recent_average']} "
                f"— check for an upstream API issue or identity_map.json drift before "
                f"treating this as real."
            )

        publish_with_deadletter(
            self.sns,
            config.log_review_sns_topic_arn,
            "AUTOMATED_LOG_REVIEW — MCIG Reconciliation Engine",
            "\n".join(lines),
            log_dir=config.log_dir,
        )