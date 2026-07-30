"""
test_idempotency.py — Validates ledger.py's composite key behavior per
ADR-002: the same finding_id recurring across separate runs produces
distinct rows (history preserved), while a single run's writes don't
duplicate.
"""

import os
import tempfile
import pytest

from scripts.ledger import Ledger


@pytest.fixture
def temp_ledger():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.remove(path)  # Ledger._init_schema creates it fresh
    ledger = Ledger(db_path=path)
    yield ledger
    os.remove(path)


SAMPLE_FINDINGS = [
    {"finding_id": "aaa111", "finding_type": "MISSING_MFA", "identity": "test-user", "detail": {"x": 1}},
    {"finding_id": "bbb222", "finding_type": "ORPHANED_ACCOUNT", "identity": "test-user-2", "detail": {"y": 2}},
]


def test_single_run_writes_expected_row_count(temp_ledger):
    run_ts = temp_ledger.write_findings(SAMPLE_FINDINGS)
    rows = temp_ledger.get_findings_for_run(run_ts)
    assert len(rows) == 2


def test_two_runs_preserve_history_not_duplicates(temp_ledger):
    run_ts_1 = temp_ledger.write_findings(SAMPLE_FINDINGS)
    run_ts_2 = temp_ledger.write_findings(SAMPLE_FINDINGS)

    assert run_ts_1 != run_ts_2

    all_rows = temp_ledger.get_all_findings()
    assert len(all_rows) == 4

    finding_ids_run1 = {r["finding_id"] for r in temp_ledger.get_findings_for_run(run_ts_1)}
    finding_ids_run2 = {r["finding_id"] for r in temp_ledger.get_findings_for_run(run_ts_2)}
    assert finding_ids_run1 == finding_ids_run2


def test_mark_remediated_only_affects_target_row(temp_ledger):
    run_ts = temp_ledger.write_findings(SAMPLE_FINDINGS)
    temp_ledger.mark_remediated(run_ts, "aaa111")

    rows = {r["finding_id"]: r["remediated"] for r in temp_ledger.get_findings_for_run(run_ts)}
    assert rows["aaa111"] == 1
    assert rows["bbb222"] == 0


def test_detail_field_round_trips_as_dict(temp_ledger):
    run_ts = temp_ledger.write_findings(SAMPLE_FINDINGS)
    rows = temp_ledger.get_findings_for_run(run_ts)
    detail = next(r["detail"] for r in rows if r["finding_id"] == "aaa111")
    assert detail == {"x": 1}