"""
reconcile.py — Main entrypoint for the reconciliation engine. Fetches from
Okta, AWS, and GCP concurrently, runs the diff logic, writes findings to
the SQLite ledger. This is what Phase 4.9's systemd timer invokes on a
schedule.
"""

import logging
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

from scripts.config import config
from scripts.identity_map import IdentityMap
from scripts.clients.okta_client import OktaClient
from scripts.clients.aws_client import AWSClient
from scripts.clients.gcp_client import GCPClient
from scripts.diff import run_diff, check_identity_map_drift
from scripts.ledger import Ledger
from scripts.s3_ingest import S3Ingest

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("reconcile")


def fetch_okta():
    client = OktaClient(token=config.get_okta_token())
    return client.get_valid_usernames()


def fetch_aws():
    client = AWSClient(region=config.aws_region)
    return client.get_findings_data()


def fetch_gcp():
    client = GCPClient(
        wif_config=config.get_gcp_wif_config(),
        project_id=config.gcp_lab_project_id,
    )
    return client.get_service_accounts_with_keys()


def run_reconciliation() -> dict:
    """
    Runs one full reconciliation cycle. Returns a summary dict:
    {"run_timestamp": str, "finding_count": int, "findings": list[dict]}
    Raises on any source fetch failure — a partial reconciliation (e.g.
    GCP fetch failed silently) would produce misleading findings, so this
    fails loudly rather than reporting incomplete data as complete.
    """
    log.info("Starting reconciliation run")
    identity_map = IdentityMap()

    sources = {"okta": fetch_okta, "aws": fetch_aws, "gcp": fetch_gcp}
    results = {}

    with ThreadPoolExecutor(max_workers=3) as executor:
        future_to_source = {
            executor.submit(fn): name for name, fn in sources.items()
        }
        for future in as_completed(future_to_source):
            source_name = future_to_source[future]
            try:
                results[source_name] = future.result()
                log.info(f"{source_name} fetch succeeded")
            except Exception as e:
                log.error(f"{source_name} fetch FAILED: {e}")
                raise RuntimeError(
                    f"Reconciliation aborted: {source_name} fetch failed"
                ) from e

    log.info("All sources fetched, running diff")
    findings = run_diff(
        okta_valid_usernames=results["okta"],
        aws_findings_data=results["aws"],
        gcp_service_accounts_with_keys=results["gcp"],
        identity_map=identity_map,
    )

    drift_findings = check_identity_map_drift(
        okta_valid_usernames=results["okta"],
        identity_map=identity_map,
    )
    if drift_findings:
        log.warning(f"identity_map.json drift detected: {len(drift_findings)} finding(s)")
    findings.extend(drift_findings)

    log.info(f"Diff complete: {len(findings)} findings")

    ledger = Ledger(db_path=config.db_path)
    run_timestamp = ledger.write_findings(findings)
    log.info(f"Findings written to ledger, run_timestamp={run_timestamp}")

    s3_ingest = S3Ingest()
    s3_key = s3_ingest.ingest_run(run_timestamp, identity_map=identity_map)
    log.info(f"Findings ingested to S3: {s3_key}")

    return {
        "run_timestamp": run_timestamp,
        "finding_count": len(findings),
        "findings": findings,
    }


if __name__ == "__main__":
    try:
        summary = run_reconciliation()
        log.info(f"Reconciliation complete: {summary['finding_count']} findings")
        sys.exit(0)
    except Exception as e:
        log.error(f"Reconciliation failed: {e}")
        sys.exit(1)
