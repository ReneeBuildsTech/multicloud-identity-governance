"""
reconcile.py — Main entrypoint for the reconciliation engine. Fetches from
Okta, AWS, and GCP concurrently, runs the diff logic, writes findings to
the SQLite ledger. This is what Phase 4.9's systemd timer invokes on a
schedule.
"""

import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from scripts.config import config
from scripts.identity_map import IdentityMap
from scripts.clients.okta_client import OktaClient
from scripts.clients.aws_client import AWSClient
from scripts.clients.gcp_client import GCPClient
from scripts.diff import (
    run_diff,
    check_identity_map_drift,
    check_ungoverned_service_accounts,
    check_overly_permissive_iam_bindings,
    check_service_account_key_rotation_drift,
    check_gcp_identity_map_drift,
    check_public_gcs_buckets,
)
from scripts.ledger import Ledger
from scripts.s3_ingest import S3Ingest
from scripts.metrics import record_reconciliation_run, push_metrics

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


def fetch_gcp_service_accounts():
    # ITDR Wave Sub-wave 4: a separate fetch (and separate GCPClient
    # instance) from fetch_gcp() above, rather than folding into it —
    # keeps run_diff()'s existing gcp_service_accounts_with_keys shape
    # untouched, same as how check_identity_map_drift() gets its own
    # fetch/call site instead of being folded into run_diff().
    client = GCPClient(
        wif_config=config.get_gcp_wif_config(),
        project_id=config.gcp_lab_project_id,
    )
    return client.list_service_accounts()


def fetch_gcp_iam_bindings():
    # GCP coverage expansion, finding type 1: same separate-fetch/
    # separate-GCPClient-instance pattern as fetch_gcp_service_accounts()
    # above, for the same reason — keeps every other fetch's shape
    # untouched. Scoped to config.gcp_lab_project_id, same project every
    # other GCP-side check already targets — ADR-005's whole point was
    # keeping the hosting project (reneebuilds-hosting) outside
    # reconciliation's IAM boundary, so this does not extend scope there.
    client = GCPClient(
        wif_config=config.get_gcp_wif_config(),
        project_id=config.gcp_lab_project_id,
    )
    return client.get_iam_policy_bindings()


def fetch_gcp_key_metadata():
    # GCP coverage expansion, finding type 2: same separate-fetch/
    # separate-GCPClient-instance pattern as fetch_gcp_iam_bindings()
    # above, for the same reason and same project scope (config.gcp_lab_project_id).
    client = GCPClient(
        wif_config=config.get_gcp_wif_config(),
        project_id=config.gcp_lab_project_id,
    )
    return client.get_service_account_key_metadata()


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

    sources = {
        "okta": fetch_okta,
        "aws": fetch_aws,
        "gcp": fetch_gcp,
        "gcp_service_accounts": fetch_gcp_service_accounts,
        "gcp_iam_bindings": fetch_gcp_iam_bindings,
        "gcp_key_metadata": fetch_gcp_key_metadata,
    }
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

    ungoverned_sa_findings = check_ungoverned_service_accounts(
        live_gcp_service_accounts=results["gcp_service_accounts"],
        identity_map=identity_map,
    )
    if ungoverned_sa_findings:
        log.warning(f"Ungoverned service accounts detected: {len(ungoverned_sa_findings)} finding(s)")
    findings.extend(ungoverned_sa_findings)

    overly_permissive_findings = check_overly_permissive_iam_bindings(
        gcp_iam_bindings=results["gcp_iam_bindings"],
        identity_map=identity_map,
    )
    if overly_permissive_findings:
        log.warning(f"Overly-permissive IAM bindings detected: {len(overly_permissive_findings)} finding(s)")
    findings.extend(overly_permissive_findings)

    key_rotation_findings = check_service_account_key_rotation_drift(
        gcp_key_metadata=results["gcp_key_metadata"],
        identity_map=identity_map,
    )
    if key_rotation_findings:
        log.warning(f"Service account key rotation drift detected: {len(key_rotation_findings)} finding(s)")
    findings.extend(key_rotation_findings)

    # GCP coverage expansion, finding type 3: no new fetch source needed —
    # both inputs (results["gcp_service_accounts"], results["gcp_iam_bindings"])
    # are already fetched above, for GCP_SA_KEY_SPRAWL/UNGOVERNED_SERVICE_ACCOUNT
    # and OVERLY_PERMISSIVE_IAM_BINDING respectively. This is pure new
    # diff logic on already-fetched data.
    gcp_drift_findings = check_gcp_identity_map_drift(
        live_gcp_service_accounts=results["gcp_service_accounts"],
        gcp_iam_bindings=results["gcp_iam_bindings"],
        identity_map=identity_map,
    )
    if gcp_drift_findings:
        log.warning(f"GCP identity_map.json drift detected: {len(gcp_drift_findings)} finding(s)")
    findings.extend(gcp_drift_findings)

    # GCP coverage expansion, finding type 4 (last of the 4 locked-in
    # finding types): also no new fetch source — reuses
    # results["gcp_iam_bindings"], already fetched above for
    # OVERLY_PERMISSIVE_IAM_BINDING. No identity_map either — bucket
    # names aren't a resource type identity_map.json's schema
    # represents (see check_public_gcs_buckets()'s own docstring).
    public_bucket_findings = check_public_gcs_buckets(
        gcp_iam_bindings=results["gcp_iam_bindings"],
    )
    if public_bucket_findings:
        log.warning(f"Public GCS bucket exposure detected: {len(public_bucket_findings)} finding(s)")
    findings.extend(public_bucket_findings)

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


def _record_metrics_safely(status: str, duration_seconds: float, findings: list[dict]) -> None:
    # Metrics are observability, not part of the reconciliation contract —
    # a bug here must never turn a successful/failed run into the other.
    try:
        record_reconciliation_run(status, duration_seconds, findings)
        push_metrics("mig_reconcile")
    except Exception as metrics_err:
        log.error(f"Metrics recording/push failed (non-fatal): {metrics_err}")


if __name__ == "__main__":
    start = time.monotonic()
    try:
        summary = run_reconciliation()
        log.info(f"Reconciliation complete: {summary['finding_count']} findings")
        _record_metrics_safely("success", time.monotonic() - start, summary["findings"])
        sys.exit(0)
    except Exception as e:
        log.error(f"Reconciliation failed: {e}")
        _record_metrics_safely("failure", time.monotonic() - start, [])
        sys.exit(1)
