"""
test_failure_injection.py — Validates that reconcile.py fails loudly and
completely when any single source fetch fails, rather than silently
producing a partial/misleading reconciliation result.
"""

import pytest
from unittest.mock import patch

import scripts.reconcile as reconcile_module


def test_gcp_failure_aborts_entire_run():
    with patch.object(reconcile_module, "fetch_okta", return_value={"user@example.com"}), \
         patch.object(reconcile_module, "fetch_aws", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp", side_effect=RuntimeError("simulated GCP outage")), \
         patch.object(reconcile_module, "fetch_gcp_service_accounts", return_value=set()), \
         patch.object(reconcile_module, "fetch_gcp_iam_bindings", return_value=[]), \
         patch.object(reconcile_module, "fetch_gcp_key_metadata", return_value={}):

        with pytest.raises(RuntimeError, match="Reconciliation aborted"):
            reconcile_module.run_reconciliation()


def test_gcp_service_accounts_failure_aborts_entire_run():
    # ITDR Wave Sub-wave 4: fetch_gcp_service_accounts is a distinct
    # ThreadPoolExecutor source from fetch_gcp — its own failure must abort
    # the run the same way, not get silently swallowed.
    with patch.object(reconcile_module, "fetch_okta", return_value={"user@example.com"}), \
         patch.object(reconcile_module, "fetch_aws", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp_service_accounts", side_effect=RuntimeError("simulated GCP outage")), \
         patch.object(reconcile_module, "fetch_gcp_iam_bindings", return_value=[]), \
         patch.object(reconcile_module, "fetch_gcp_key_metadata", return_value={}):

        with pytest.raises(RuntimeError, match="Reconciliation aborted"):
            reconcile_module.run_reconciliation()


def test_gcp_iam_bindings_failure_aborts_entire_run():
    # GCP coverage expansion, finding type 1: fetch_gcp_iam_bindings is
    # its own distinct ThreadPoolExecutor source, same as
    # fetch_gcp_service_accounts above — its failure must abort the run
    # the same way, not get silently swallowed.
    with patch.object(reconcile_module, "fetch_okta", return_value={"user@example.com"}), \
         patch.object(reconcile_module, "fetch_aws", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp_service_accounts", return_value=set()), \
         patch.object(reconcile_module, "fetch_gcp_iam_bindings", side_effect=RuntimeError("simulated GCP outage")), \
         patch.object(reconcile_module, "fetch_gcp_key_metadata", return_value={}):

        with pytest.raises(RuntimeError, match="Reconciliation aborted"):
            reconcile_module.run_reconciliation()


def test_gcp_key_metadata_failure_aborts_entire_run():
    # GCP coverage expansion, finding type 2: fetch_gcp_key_metadata is
    # its own distinct ThreadPoolExecutor source, same as
    # fetch_gcp_iam_bindings above — its failure must abort the run the
    # same way, not get silently swallowed.
    with patch.object(reconcile_module, "fetch_okta", return_value={"user@example.com"}), \
         patch.object(reconcile_module, "fetch_aws", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp_service_accounts", return_value=set()), \
         patch.object(reconcile_module, "fetch_gcp_iam_bindings", return_value=[]), \
         patch.object(reconcile_module, "fetch_gcp_key_metadata", side_effect=RuntimeError("simulated GCP outage")):

        with pytest.raises(RuntimeError, match="Reconciliation aborted"):
            reconcile_module.run_reconciliation()


def test_aws_failure_aborts_entire_run():
    with patch.object(reconcile_module, "fetch_okta", return_value={"user@example.com"}), \
         patch.object(reconcile_module, "fetch_aws", side_effect=RuntimeError("simulated AWS outage")), \
         patch.object(reconcile_module, "fetch_gcp", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp_service_accounts", return_value=set()), \
         patch.object(reconcile_module, "fetch_gcp_iam_bindings", return_value=[]), \
         patch.object(reconcile_module, "fetch_gcp_key_metadata", return_value={}):

        with pytest.raises(RuntimeError, match="Reconciliation aborted"):
            reconcile_module.run_reconciliation()


def test_okta_failure_aborts_entire_run():
    with patch.object(reconcile_module, "fetch_okta", side_effect=RuntimeError("simulated Okta outage")), \
         patch.object(reconcile_module, "fetch_aws", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp_service_accounts", return_value=set()), \
         patch.object(reconcile_module, "fetch_gcp_iam_bindings", return_value=[]), \
         patch.object(reconcile_module, "fetch_gcp_key_metadata", return_value={}):

        with pytest.raises(RuntimeError, match="Reconciliation aborted"):
            reconcile_module.run_reconciliation()


def test_all_sources_succeed_produces_summary():
    with patch.object(reconcile_module, "fetch_okta", return_value={"user@example.com"}), \
         patch.object(reconcile_module, "fetch_aws", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp_service_accounts", return_value=set()), \
         patch.object(reconcile_module, "fetch_gcp_iam_bindings", return_value=[]), \
         patch.object(reconcile_module, "fetch_gcp_key_metadata", return_value={}), \
         patch.object(reconcile_module, "Ledger") as mock_ledger_cls, \
         patch.object(reconcile_module, "S3Ingest") as mock_s3_cls:

        mock_ledger_cls.return_value.write_findings.return_value = "fake-run-ts"
        mock_s3_cls.return_value.ingest_run.return_value = "fake-s3-key"

        summary = reconcile_module.run_reconciliation()
        assert summary["run_timestamp"] == "fake-run-ts"
        assert isinstance(summary["finding_count"], int)


def test_identity_map_drift_findings_are_merged_into_run():
    """
    check_identity_map_drift() runs alongside run_diff() and its findings
    must actually reach the ledger, not just get computed and discarded.
    """
    with patch.object(reconcile_module, "fetch_okta", return_value=set()), \
         patch.object(reconcile_module, "fetch_aws", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp_service_accounts", return_value=set()), \
         patch.object(reconcile_module, "fetch_gcp_iam_bindings", return_value=[]), \
         patch.object(reconcile_module, "fetch_gcp_key_metadata", return_value={}), \
         patch.object(reconcile_module, "Ledger") as mock_ledger_cls, \
         patch.object(reconcile_module, "S3Ingest") as mock_s3_cls:

        mock_ledger_cls.return_value.write_findings.return_value = "fake-run-ts"
        mock_s3_cls.return_value.ingest_run.return_value = "fake-s3-key"

        summary = reconcile_module.run_reconciliation()

        written_findings = mock_ledger_cls.return_value.write_findings.call_args[0][0]
        drift_types = {f["finding_type"] for f in written_findings}
        # With fetch_okta returning an empty live set and the fixture
        # mapping having user-a with okta_username set, that's a
        # guaranteed STALE_MAPPING drift finding in the merged list.
        assert "IDENTITY_MAP_DRIFT" in drift_types
