"""
test_metrics.py — Validates scripts/metrics.py: recording functions update
the right series, and push_metrics() is genuinely best-effort (no-op when
unconfigured, never raises on a push failure).

Counters/Gauges are created once at import time on prometheus_client's
process-global default registry, so tests read deltas (before/after),
not absolute values — other tests in the same process may have already
incremented the same series.
"""

import os
from unittest.mock import patch, MagicMock

import pytest

from scripts import metrics
from scripts.remediate import RemediationEngine


def _counter_value(counter, **labels):
    return counter.labels(**labels)._value.get() if labels else counter._value.get()


def test_record_reconciliation_run_success_updates_all_series():
    before_runs = _counter_value(metrics.RECONCILIATION_RUNS, status="success")
    before_findings = _counter_value(metrics.FINDINGS_TOTAL, finding_type="INACTIVE_CREDENTIAL")

    findings = [
        {"finding_type": "INACTIVE_CREDENTIAL"},
        {"finding_type": "INACTIVE_CREDENTIAL"},
        {"finding_type": "MISSING_MFA"},
    ]
    metrics.record_reconciliation_run("success", 1.5, findings)

    assert _counter_value(metrics.RECONCILIATION_RUNS, status="success") == before_runs + 1
    assert _counter_value(metrics.FINDINGS_TOTAL, finding_type="INACTIVE_CREDENTIAL") == before_findings + 2
    # Gauge should reflect "now", not some stale value
    assert abs(metrics.RECONCILIATION_LAST_SUCCESS._value.get() - _now()) < 5


def test_record_reconciliation_run_failure_does_not_touch_findings_or_gauge():
    metrics.RECONCILIATION_LAST_SUCCESS.set(12345.0)
    before_failures = _counter_value(metrics.RECONCILIATION_RUNS, status="failure")

    metrics.record_reconciliation_run("failure", 0.5, [])

    assert _counter_value(metrics.RECONCILIATION_RUNS, status="failure") == before_failures + 1
    # A failed run must not advance the "last success" staleness signal
    assert metrics.RECONCILIATION_LAST_SUCCESS._value.get() == 12345.0


def test_record_remediation_action_increments_labeled_series():
    before = _counter_value(metrics.REMEDIATION_ACTIONS, finding_type="INACTIVE_CREDENTIAL", outcome="auto_remediated")
    metrics.record_remediation_action("INACTIVE_CREDENTIAL", "auto_remediated")
    after = _counter_value(metrics.REMEDIATION_ACTIONS, finding_type="INACTIVE_CREDENTIAL", outcome="auto_remediated")
    assert after == before + 1


def test_record_deadletter_alert_increments():
    before = _counter_value(metrics.DEADLETTER_ALERTS)
    metrics.record_deadletter_alert()
    after = _counter_value(metrics.DEADLETTER_ALERTS)
    assert after == before + 1


def test_push_metrics_is_noop_without_pushgateway_url():
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("PUSHGATEWAY_URL", None)
        with patch("scripts.metrics.push_to_gateway") as mock_push:
            metrics.push_metrics("mig_reconcile")
            mock_push.assert_not_called()


def test_push_metrics_calls_push_to_gateway_when_configured():
    with patch.dict(os.environ, {"PUSHGATEWAY_URL": "http://fake-pushgateway:9091"}):
        with patch("scripts.metrics.push_to_gateway") as mock_push:
            metrics.push_metrics("mig_reconcile")
            mock_push.assert_called_once()
            _, kwargs = mock_push.call_args
            assert kwargs["job"] == "mig_reconcile"


def test_push_metrics_never_raises_on_failure():
    # A metrics outage must never fail the run it's describing — this is
    # the one behavior this module exists to guarantee.
    with patch.dict(os.environ, {"PUSHGATEWAY_URL": "http://fake-pushgateway:9091"}):
        with patch("scripts.metrics.push_to_gateway", side_effect=Exception("connection refused")):
            metrics.push_metrics("mig_reconcile")  # must not raise


def _now():
    import time
    return time.time()


# --- RemediationEngine metrics emission, safely mocked ---------------------
#
# RemediationEngine.remediate() is never invoked in production today (see
# ITDR_WAVE_BUILD_LOG.md) — only this suite and test_circuit_breaker.py ever
# construct it, and always with boto3/AWSClient/Ledger mocked. Calling it
# with plain synthetic findings and real clients would risk a real SNS
# publish (alert-only findings) or a real AWS IAM key deletion
# (INACTIVE_CREDENTIAL), so this reuses test_circuit_breaker.py's exact
# mocking fixture rather than inventing a "lighter" one.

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
         patch("scripts.remediate.Ledger") as mock_ledger_cls, \
         patch("scripts.remediate.push_metrics") as mock_push_metrics:

        mock_sns = MagicMock()
        mock_boto_client.return_value = mock_sns

        mock_aws_instance = MagicMock()
        mock_aws_instance.get_access_key_ids.return_value = ["FAKEKEYID123"]
        mock_aws_client_cls.return_value = mock_aws_instance

        mock_ledger_instance = MagicMock()
        mock_ledger_cls.return_value = mock_ledger_instance

        engine = RemediationEngine()
        engine._test_push_metrics = mock_push_metrics
        yield engine


def test_remediate_records_auto_remediated_metric(mocked_engine):
    before = _counter_value(metrics.REMEDIATION_ACTIONS, finding_type="INACTIVE_CREDENTIAL", outcome="auto_remediated")
    findings = [make_finding("id-1", "INACTIVE_CREDENTIAL", "user-1")]

    mocked_engine.remediate(findings, "test-run-ts")

    after = _counter_value(metrics.REMEDIATION_ACTIONS, finding_type="INACTIVE_CREDENTIAL", outcome="auto_remediated")
    assert after == before + 1


def test_remediate_records_alert_only_metric(mocked_engine):
    before = _counter_value(metrics.REMEDIATION_ACTIONS, finding_type="MISSING_MFA", outcome="alert_only")
    findings = [make_finding("mfa-1", "MISSING_MFA", "user-mfa")]

    mocked_engine.remediate(findings, "test-run-ts")

    after = _counter_value(metrics.REMEDIATION_ACTIONS, finding_type="MISSING_MFA", outcome="alert_only")
    assert after == before + 1


def test_remediate_records_circuit_breaker_tripped_metric(mocked_engine):
    before = _counter_value(metrics.REMEDIATION_ACTIONS, finding_type="INACTIVE_CREDENTIAL", outcome="circuit_breaker_tripped")
    findings = [make_finding(f"id-{i}", "INACTIVE_CREDENTIAL", f"user-{i}") for i in range(6)]

    mocked_engine.remediate(findings, "test-run-ts")

    after = _counter_value(metrics.REMEDIATION_ACTIONS, finding_type="INACTIVE_CREDENTIAL", outcome="circuit_breaker_tripped")
    assert after == before + 1


def test_remediate_calls_push_metrics_with_correct_job_name(mocked_engine):
    findings = [make_finding("id-1", "INACTIVE_CREDENTIAL", "user-1")]

    mocked_engine.remediate(findings, "test-run-ts")

    mocked_engine._test_push_metrics.assert_called_once_with("mig_remediate")
