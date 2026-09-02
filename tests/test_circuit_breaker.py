"""
test_circuit_breaker.py — Validates ADR-007's circuit breaker: auto-
remediation halts entirely (no partial execution) when candidates exceed
the configured threshold, and alert-only findings still fire regardless.
"""

import pytest
from unittest.mock import patch, MagicMock

from scripts.remediate import RemediationEngine


def make_finding(finding_id, finding_type, identity, detail=None):
    return {
        "finding_id": finding_id,
        "finding_type": finding_type,
        "identity": identity,
        "detail": detail or {"aws_iam_user": identity},
    }


@pytest.fixture
def mocked_engine():
    with patch("scripts.remediate.boto3.client") as mock_boto_client, \
         patch("scripts.remediate.AWSClient") as mock_aws_client_cls, \
         patch("scripts.remediate.Ledger") as mock_ledger_cls:

        mock_sns = MagicMock()
        mock_boto_client.return_value = mock_sns

        mock_aws_instance = MagicMock()
        mock_aws_instance.get_access_key_ids.return_value = ["FAKEKEYID123"]
        mock_aws_client_cls.return_value = mock_aws_instance

        mock_ledger_instance = MagicMock()
        mock_ledger_cls.return_value = mock_ledger_instance

        engine = RemediationEngine()
        engine._test_sns = mock_sns
        engine._test_aws = mock_aws_instance
        engine._test_ledger = mock_ledger_instance
        yield engine


def test_under_threshold_auto_remediates(mocked_engine):
    findings = [make_finding(f"id-{i}", "INACTIVE_CREDENTIAL", f"user-{i}") for i in range(2)]
    summary = mocked_engine.remediate(findings, "test-run-ts")

    assert summary["circuit_breaker_tripped"] is False
    assert summary["auto_remediated"] == 2
    assert mocked_engine._test_aws.delete_access_key.call_count == 2


def test_over_threshold_trips_breaker_and_blocks_all_auto(mocked_engine):
    findings = [make_finding(f"id-{i}", "INACTIVE_CREDENTIAL", f"user-{i}") for i in range(6)]
    summary = mocked_engine.remediate(findings, "test-run-ts")

    assert summary["circuit_breaker_tripped"] is True
    assert summary["auto_remediated"] == 0
    mocked_engine._test_aws.delete_access_key.assert_not_called()

    breaker_calls = [
        call for call in mocked_engine._test_sns.publish.call_args_list
        if "CIRCUIT_BREAKER_TRIPPED" in str(call)
    ]
    assert len(breaker_calls) == 1


def test_alert_only_findings_fire_regardless_of_breaker_state(mocked_engine):
    findings = [make_finding(f"id-{i}", "INACTIVE_CREDENTIAL", f"user-{i}") for i in range(6)]
    findings.append(make_finding("mfa-1", "MISSING_MFA", "user-mfa"))
    findings.append(make_finding("orphan-1", "ORPHANED_ACCOUNT", "user-orphan"))

    summary = mocked_engine.remediate(findings, "test-run-ts")

    assert summary["circuit_breaker_tripped"] is True
    assert summary["alerted"] == 2


def test_identity_map_drift_is_alert_only(mocked_engine):
    findings = [make_finding("drift-1", "IDENTITY_MAP_DRIFT", "user-x", detail={"drift_type": "STALE_MAPPING"})]
    summary = mocked_engine.remediate(findings, "test-run-ts")

    assert summary["alerted"] == 1
    assert summary["auto_remediated"] == 0