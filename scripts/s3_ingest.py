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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("s3_ingest")


class S3Ingest:
    def __init__(self):
        self.s3 = boto3.client("s3", region_name=config.aws_region)
        self.bucket = config.s3_data_lake_bucket

    def ingest_run(self, run_timestamp: str) -> str:
        """
        Reads all findings for the given run_timestamp from the ledger,
        writes them as JSON Lines, uploads to a date-partitioned S3 key.
        Returns the S3 key written.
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
        return s3_key