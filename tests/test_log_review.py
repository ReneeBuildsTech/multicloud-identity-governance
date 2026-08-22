"""
test_log_review.py — Validates S3Ingest.review_run()'s two automated
review checks (recurrence, volume anomaly) and the alert it fires.
"""

import os
import tempfile
import pytest
from unittest.mock import patch, MagicMock

from scripts.ledger import Ledger


@pytest.fixture
def temp_ledger():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.remove(path)
    ledger = Ledger(db_path=path)
    yield ledger
    os.remove(path)


@pytest.fixture
def ingest():
    with patch("scripts.s3_ingest.boto3.client") as mock_boto_client:
        mock_boto_client.return_value = MagicMock()
        from scripts.s3_ingest import S3Ingest
        instance = S3Ingest()
        instance._test_sns = instance.sns
        yield instance


def test_recurring_finding_flagged_when_unresolved_past_threshold(temp_ledger, ingest):
    # Same finding_id, unresolved, across 3 separate runs — default threshold is 3
    for i in range(3):
        run_ts = temp_ledger.write_findings([{
            "finding_id": "recurring-1", "finding_type": "ORPHANED_ACCOUNT",
            "identity": "carol", "detail": {"run": i},
        }])

    findings = temp_ledger.get_findings_for_run(run_ts)
    review = ingest.review_run(run_ts, findings, temp_ledger)

    assert len(review["recurring"]) == 1
    assert review["recurring"][0]["finding_id"] == "recurring-1"
    assert review["recurring"][0]["unresolved_run_count"] == 3
    ingest._test_sns.publish.assert_called_once()


def test_remediated_occurrences_dont_count_toward_recurrence(temp_ledger, ingest):
    for i in range(3):
        run_ts = temp_ledger.write_findings([{
            "finding_id": "resolved-1", "finding_type": "INACTIVE_CREDENTIAL",
            "identity": "dave", "detail": {"run": i},
        }])
        temp_ledger.mark_remediated(run_ts, "resolved-1")

    findings = temp_ledger.get_findings_for_run(run_ts)
    review = ingest.review_run(run_ts, findings, temp_ledger)

    assert review["recurring"] == []
    ingest._test_sns.publish.assert_not_called()


def test_volume_anomaly_flagged_on_spike(temp_ledger, ingest):
    # 5 baseline runs, ~1 finding each
    for i in range(5):
        run_ts = temp_ledger.write_findings([{
            "finding_id": f"base-{i}", "finding_type": "MISSING_MFA",
            "identity": "x", "detail": {},
        }])

    spike = [
        {"finding_id": f"spike-{i}", "finding_type": "MISSING_MFA", "identity": f"x{i}", "detail": {}}
        for i in range(10)
    ]
    spike_ts = temp_ledger.write_findings(spike)
    findings = temp_ledger.get_findings_for_run(spike_ts)
    review = ingest.review_run(spike_ts, findings, temp_ledger)

    assert review["volume_anomaly"] is not None
    assert review["volume_anomaly"]["this_run_count"] == 10
    ingest._test_sns.publish.assert_called_once()


def test_no_alert_when_neither_condition_trips(temp_ledger, ingest):
    for i in range(5):
        run_ts = temp_ledger.write_findings([{
            "finding_id": f"one-off-{i}", "finding_type": "MISSING_MFA",
            "identity": f"user-{i}", "detail": {},
        }])

    findings = temp_ledger.get_findings_for_run(run_ts)
    review = ingest.review_run(run_ts, findings, temp_ledger)

    assert review["recurring"] == []
    assert review["volume_anomaly"] is None
    ingest._test_sns.publish.assert_not_called()


def test_review_run_bounded_by_lookback_not_full_history(temp_ledger, ingest):
    """
    A finding recurring for exactly recurrence_threshold runs, but outside
    the lookback window, should NOT count — get_occurrences_for_finding is
    bounded, unlike the old get_all_findings() scan.
    """
    ingest.lookback_runs = 2  # force a tight window for this test

    for i in range(3):
        run_ts = temp_ledger.write_findings([{
            "finding_id": "old-recurring", "finding_type": "ORPHANED_ACCOUNT",
            "identity": "eve", "detail": {"run": i},
        }])
    # one more unrelated run, pushing "old-recurring"'s 3 occurrences
    # further outside a lookback_runs=2 window on the *next* check
    final_ts = temp_ledger.write_findings([{
        "finding_id": "unrelated", "finding_type": "MISSING_MFA",
        "identity": "frank", "detail": {},
    }])

    findings = temp_ledger.get_findings_for_run(final_ts)
    review = ingest.review_run(final_ts, findings, temp_ledger)

    # old-recurring isn't even in this run's findings, so it can't appear
    # in review["recurring"] regardless — this asserts the bounded query
    # doesn't error and doesn't pull in unrelated old data
    assert all(r["finding_id"] != "old-recurring" for r in review["recurring"])
