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
         patch.object(reconcile_module, "fetch_gcp", side_effect=RuntimeError("simulated GCP outage")):

        with pytest.raises(RuntimeError, match="Reconciliation aborted"):
            reconcile_module.run_reconciliation()


def test_aws_failure_aborts_entire_run():
    with patch.object(reconcile_module, "fetch_okta", return_value={"user@example.com"}), \
         patch.object(reconcile_module, "fetch_aws", side_effect=RuntimeError("simulated AWS outage")), \
         patch.object(reconcile_module, "fetch_gcp", return_value={}):

        with pytest.raises(RuntimeError, match="Reconciliation aborted"):
            reconcile_module.run_reconciliation()


def test_okta_failure_aborts_entire_run():
    with patch.object(reconcile_module, "fetch_okta", side_effect=RuntimeError("simulated Okta outage")), \
         patch.object(reconcile_module, "fetch_aws", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp", return_value={}):

        with pytest.raises(RuntimeError, match="Reconciliation aborted"):
            reconcile_module.run_reconciliation()


def test_all_sources_succeed_produces_summary():
    with patch.object(reconcile_module, "fetch_okta", return_value={"user@example.com"}), \
         patch.object(reconcile_module, "fetch_aws", return_value={}), \
         patch.object(reconcile_module, "fetch_gcp", return_value={}), \
         patch.object(reconcile_module, "Ledger") as mock_ledger_cls, \
         patch.object(reconcile_module, "S3Ingest") as mock_s3_cls:

        mock_ledger_cls.return_value.write_findings.return_value = "fake-run-ts"
        mock_s3_cls.return_value.ingest_run.return_value = "fake-s3-key"

        summary = reconcile_module.run_reconciliation()
        assert summary["run_timestamp"] == "fake-run-ts"
        assert isinstance(summary["finding_count"], int)