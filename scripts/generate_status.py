#!/usr/bin/env python3
"""
generate_status.py — Queries the Athena federated findings data lake and
writes a static status.json snapshot, then commits + pushes it to the
public site repo so the existing GitHub Actions pipeline deploys it.

Read-only, aggregate + recent-findings summary only.
"""
import boto3
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

from scripts.config import config

ATHENA_DATABASE = "mcig_findings_db"
ATHENA_WORKGROUP = "primary"
ATHENA_OUTPUT = f"s3://{config.athena_results_bucket}/"
AWS_REGION = "us-east-1"

# SITE_CONTENT_DIR: separate repo clone this script writes status.json into,
# not nested under PROJECT_DIR. Defaults to a sibling of PROJECT_DIR (the
# layout documented in BUILD_LOG.md) if not overridden.
SITE_REPO_DIR = os.environ.get("SITE_CONTENT_DIR") or os.path.join(
    os.path.dirname(config.project_dir), "site-content-actual"
)
STATUS_FILE = f"{SITE_REPO_DIR}/status.json"

SUMMARY_QUERY = """
SELECT
  finding_type,
  COUNT(*) AS total_findings,
  SUM(remediated) AS auto_remediated,
  COUNT(*) - SUM(remediated) AS alert_only
FROM mcig_findings_db.findings
GROUP BY finding_type
ORDER BY total_findings DESC
"""

LAST_RUN_QUERY = "SELECT MAX(run_timestamp) AS last_run FROM mcig_findings_db.findings"

RECENT_QUERY = """
SELECT run_timestamp, finding_type, identity, remediated
FROM mcig_findings_db.findings
ORDER BY run_timestamp DESC
LIMIT 10
"""


def run_athena_query(client, query, max_wait=60):
    resp = client.start_query_execution(
        QueryString=query,
        QueryExecutionContext={"Database": ATHENA_DATABASE},
        WorkGroup=ATHENA_WORKGROUP,
        ResultConfiguration={"OutputLocation": ATHENA_OUTPUT},
    )
    query_id = resp["QueryExecutionId"]

    waited = 0
    while waited < max_wait:
        status = client.get_query_execution(QueryExecutionId=query_id)
        state = status["QueryExecution"]["Status"]["State"]
        if state == "SUCCEEDED":
            break
        if state in ("FAILED", "CANCELLED"):
            reason = status["QueryExecution"]["Status"].get("StateChangeReason", "unknown")
            raise RuntimeError(f"Athena query failed ({state}): {reason}")
        time.sleep(2)
        waited += 2
    else:
        raise TimeoutError(f"Athena query did not complete within {max_wait}s")

    results = client.get_query_results(QueryExecutionId=query_id)
    rows = results["ResultSet"]["Rows"]
    header = [col["VarCharValue"] for col in rows[0]["Data"]]
    data = []
    for row in rows[1:]:
        values = [cell.get("VarCharValue", "") for cell in row["Data"]]
        data.append(dict(zip(header, values)))
    return data


def main():
    client = boto3.client("athena", region_name=AWS_REGION)

    print("Querying finding-type summary...")
    summary_rows = run_athena_query(client, SUMMARY_QUERY)

    print("Querying last run timestamp...")
    last_run_rows = run_athena_query(client, LAST_RUN_QUERY)
    last_run = last_run_rows[0]["last_run"] if last_run_rows else None

    print("Querying recent findings...")
    recent_rows = run_athena_query(client, RECENT_QUERY)

    status = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "last_reconciliation_run": last_run,
        "summary": [
            {
                "finding_type": r["finding_type"],
                "total": int(r["total_findings"]),
                "auto_remediated": int(r["auto_remediated"]) if r.get("auto_remediated") else 0,
                "alert_only": int(r["alert_only"]) if r.get("alert_only") else 0,
            }
            for r in summary_rows
        ],
        "recent_findings": [
            {
                "timestamp": r["run_timestamp"],
                "finding_type": r["finding_type"],
                "identity": r["identity"],
                "remediated": r.get("remediated") == "1",
            }
            for r in recent_rows
        ],
    }

    # This clone exists only to publish status.json and can go stale
    # relative to the separate clone used for manual site edits — synced
    # once already (2026-09-05) after a non-fast-forward push failure went
    # unnoticed since 2026-08-10. Must run before writing STATUS_FILE below:
    # rebase refuses to run against unstaged changes. See BUILD_LOG.md.
    subprocess.run(["git", "-C", SITE_REPO_DIR, "pull", "--rebase", "origin", "main"], check=True)

    with open(STATUS_FILE, "w") as f:
        json.dump(status, f, indent=2)
    print(f"Wrote {STATUS_FILE}")

    # Only commit if something actually changed — handles both new-file
    # and modified-file cases (plain `git diff` misses untracked files)
    result = subprocess.run(
        ["git", "-C", SITE_REPO_DIR, "status", "--porcelain", "status.json"],
        capture_output=True, text=True
    )
    if not result.stdout.strip():
        print("No changes to status.json — skipping commit.")
        return

    subprocess.run(["git", "-C", SITE_REPO_DIR, "add", "status.json"], check=True)
    subprocess.run(
        ["git", "-C", SITE_REPO_DIR, "commit", "-m",
         f"chore: update status page data ({datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')})"],
        check=True,
    )
    subprocess.run(["git", "-C", SITE_REPO_DIR, "push", "origin", "main"], check=True)
    print("Pushed status.json update — deploy pipeline will pick it up.")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"ERROR generating status page: {e}", file=sys.stderr)
        sys.exit(1)
