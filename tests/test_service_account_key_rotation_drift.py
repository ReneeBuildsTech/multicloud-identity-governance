"""
test_service_account_key_rotation_drift.py — Validates
check_service_account_key_rotation_drift() (GCP coverage expansion,
finding type 2).

Mirrors test_overly_permissive_iam_bindings.py's structure — real live
data proves the negative case (nothing on DENYLIST_ENTRY_28 gets flagged
today), explicitly-labeled synthetic fixture data proves the positive
case, since the project's org policy blocks USER_MANAGED key creation
entirely (same real constraint documented for GCP_SA_KEY_SPRAWL in
BUILD_LOG.md) — there is no real overdue user-managed key to test
against.
"""

import os
from datetime import datetime, timezone

import pytest

from scripts.diff import check_service_account_key_rotation_drift, SERVICE_ACCOUNT_KEY_MAX_AGE_DAYS
from scripts.identity_map import IdentityMap

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture
def identity_map():
    return IdentityMap(map_path=os.path.join(FIXTURES_DIR, "identity_map_fixture.json"))


# Structure captured from real output — `gcloud iam service-accounts
# keys list` and iam_admin_v1.IAMClient.list_service_account_keys(),
# both run against the lab project on 2026-09-17 (each of its two
# service accounts holds exactly one key, both Google's own
# SYSTEM_MANAGED, ~2-year validity window). Identifiers replaced with
# placeholders below.
REAL_MIG_LAB_KEY_METADATA = {
    "DENYLIST_ENTRY_29@DENYLIST_ENTRY_28.iam.gserviceaccount.com": [
        {
            "key_id": "98cbbc29e857f87bfef073deb19e91b30746eecf",
            "key_type": "SYSTEM_MANAGED",
            "created_at": "2026-07-29T17:42:29+00:00",
        }
    ],
    "orphan-svc@DENYLIST_ENTRY_28.iam.gserviceaccount.com": [
        {
            "key_id": "00373b2ee9ff83bad6d344b4acb3182abba76b33",
            "key_type": "SYSTEM_MANAGED",
            "created_at": "2026-07-29T18:07:45+00:00",
        }
    ],
}

REFERENCE_TIME = datetime(2026, 9, 17, tzinfo=timezone.utc)


def test_real_mig_lab_project_flags_nothing_today(identity_map):
    # Both real keys are SYSTEM_MANAGED (Google's own rotation cycle) —
    # correctly never flagged regardless of age.
    findings = check_service_account_key_rotation_drift(
        REAL_MIG_LAB_KEY_METADATA, identity_map, reference_time=REFERENCE_TIME
    )
    assert findings == []


def test_old_user_managed_key_is_flagged(identity_map):
    # Explicitly synthetic — see module docstring: no real user-managed
    # key exists on DENYLIST_ENTRY_28 to test this against.
    findings = check_service_account_key_rotation_drift(
        {
            "sa-old-key@DENYLIST_ENTRY_28.iam.gserviceaccount.com": [
                {"key_id": "old-key-1", "key_type": "USER_MANAGED", "created_at": "2026-05-01T00:00:00+00:00"}
            ]
        },
        identity_map,
        reference_time=REFERENCE_TIME,
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding["finding_type"] == "GCP_SA_KEY_ROTATION_DRIFT"
    assert finding["identity"] == "sa-old-key@DENYLIST_ENTRY_28.iam.gserviceaccount.com"
    assert finding["detail"]["max_age_days"] == SERVICE_ACCOUNT_KEY_MAX_AGE_DAYS
    overdue = finding["detail"]["overdue_keys"][0]
    assert overdue["key_id"] == "old-key-1"
    assert overdue["age_days"] == (REFERENCE_TIME - datetime(2026, 5, 1, tzinfo=timezone.utc)).days
    assert overdue["age_days"] > SERVICE_ACCOUNT_KEY_MAX_AGE_DAYS


def test_recent_user_managed_key_is_not_flagged(identity_map):
    findings = check_service_account_key_rotation_drift(
        {
            "sa-fresh-key@DENYLIST_ENTRY_28.iam.gserviceaccount.com": [
                {"key_id": "fresh-key-1", "key_type": "USER_MANAGED", "created_at": "2026-09-01T00:00:00+00:00"}
            ]
        },
        identity_map,
        reference_time=REFERENCE_TIME,
    )
    assert findings == []


def test_old_system_managed_key_is_never_flagged(identity_map):
    # Same age as the flagged USER_MANAGED case above, but SYSTEM_MANAGED
    # — must never be flagged regardless of age.
    findings = check_service_account_key_rotation_drift(
        {
            "sa-old-system-key@DENYLIST_ENTRY_28.iam.gserviceaccount.com": [
                {"key_id": "old-system-key-1", "key_type": "SYSTEM_MANAGED", "created_at": "2026-05-01T00:00:00+00:00"}
            ]
        },
        identity_map,
        reference_time=REFERENCE_TIME,
    )
    assert findings == []


def test_mapped_service_account_resolves_to_canonical_id(identity_map):
    findings = check_service_account_key_rotation_drift(
        {
            "orphan-sa@DENYLIST_ENTRY_28.iam.gserviceaccount.com": [
                {"key_id": "k1", "key_type": "USER_MANAGED", "created_at": "2026-01-01T00:00:00+00:00"}
            ]
        },
        identity_map,
        reference_time=REFERENCE_TIME,
    )
    assert len(findings) == 1
    assert findings[0]["identity"] == "orphan-sa"


def test_multiple_overdue_keys_for_same_identity_are_aggregated_into_one_finding(identity_map):
    findings = check_service_account_key_rotation_drift(
        {
            "sa-multi-key@DENYLIST_ENTRY_28.iam.gserviceaccount.com": [
                {"key_id": "k1", "key_type": "USER_MANAGED", "created_at": "2026-01-01T00:00:00+00:00"},
                {"key_id": "k2", "key_type": "USER_MANAGED", "created_at": "2026-02-01T00:00:00+00:00"},
                {"key_id": "k3", "key_type": "USER_MANAGED", "created_at": "2026-09-10T00:00:00+00:00"},  # recent, not overdue
            ]
        },
        identity_map,
        reference_time=REFERENCE_TIME,
    )
    assert len(findings) == 1
    overdue_ids = {k["key_id"] for k in findings[0]["detail"]["overdue_keys"]}
    assert overdue_ids == {"k1", "k2"}


def test_empty_key_metadata_produces_no_findings(identity_map):
    assert check_service_account_key_rotation_drift({}, identity_map, reference_time=REFERENCE_TIME) == []


def test_finding_id_deterministic_across_calls(identity_map):
    data = {
        "sa-old-key@DENYLIST_ENTRY_28.iam.gserviceaccount.com": [
            {"key_id": "old-key-1", "key_type": "USER_MANAGED", "created_at": "2026-05-01T00:00:00+00:00"}
        ]
    }
    findings_1 = check_service_account_key_rotation_drift(data, identity_map, reference_time=REFERENCE_TIME)
    findings_2 = check_service_account_key_rotation_drift(data, identity_map, reference_time=REFERENCE_TIME)
    assert findings_1[0]["finding_id"] == findings_2[0]["finding_id"]
