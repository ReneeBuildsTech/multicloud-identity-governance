"""
test_diff_logic.py — Validates run_diff() against known-good scenarios,
including the GCP_SA_KEY_SPRAWL finding, which real live data can't
produce (org policy blocks user-managed key creation — see BUILD_LOG.md).
"""

import json
import os
import pytest

from scripts.diff import run_diff
from scripts.identity_map import IdentityMap

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture
def identity_map():
    return IdentityMap(map_path=os.path.join(FIXTURES_DIR, "identity_map_fixture.json"))


@pytest.fixture
def gcp_key_sprawl_data():
    with open(os.path.join(FIXTURES_DIR, "gcp_asset_inventory_fixture.json")) as f:
        return json.load(f)


def test_orphaned_account_detected(identity_map):
    findings = run_diff(
        okta_valid_usernames={"usera@example.com"},
        aws_findings_data={},
        gcp_service_accounts_with_keys={},
        identity_map=identity_map,
    )
    types_by_identity = {f["identity"]: f["finding_type"] for f in findings}
    assert types_by_identity.get("orphan-user") == "ORPHANED_ACCOUNT"
    assert types_by_identity.get("orphan-sa") == "ORPHANED_ACCOUNT"
    assert "user-a" not in types_by_identity


def test_missing_mfa_detected(identity_map):
    findings = run_diff(
        okta_valid_usernames={"usera@example.com"},
        aws_findings_data={
            "usera": {"mfa_active": False, "access_key_1_active": False, "has_any_key": False},
        },
        gcp_service_accounts_with_keys={},
        identity_map=identity_map,
    )
    missing_mfa = [f for f in findings if f["finding_type"] == "MISSING_MFA"]
    assert len(missing_mfa) == 1
    assert missing_mfa[0]["identity"] == "user-a"


def test_inactive_credential_requires_key_to_exist(identity_map):
    findings = run_diff(
        okta_valid_usernames={"usera@example.com"},
        aws_findings_data={
            "usera": {"mfa_active": True, "access_key_1_active": False, "has_any_key": False},
        },
        gcp_service_accounts_with_keys={},
        identity_map=identity_map,
    )
    inactive = [f for f in findings if f["finding_type"] == "INACTIVE_CREDENTIAL"]
    assert len(inactive) == 0


def test_inactive_credential_detected_when_key_exists(identity_map):
    findings = run_diff(
        okta_valid_usernames={"usera@example.com"},
        aws_findings_data={
            "usera": {"mfa_active": True, "access_key_1_active": False, "has_any_key": True},
        },
        gcp_service_accounts_with_keys={},
        identity_map=identity_map,
    )
    inactive = [f for f in findings if f["finding_type"] == "INACTIVE_CREDENTIAL"]
    assert len(inactive) == 1
    assert inactive[0]["identity"] == "user-a"


def test_inactive_credential_carries_last_used_date_as_occurrence_proxy(identity_map):
    # ITDR Wave Sub-wave 2: ledger.py has no real occurrence timestamp,
    # only a detection/write one — access_key_1_last_used_date is the best
    # available real proxy for this one finding type (see aws_client.py's
    # get_findings_data() docstring and ITDR_WAVE_BUILD_LOG.md).
    findings = run_diff(
        okta_valid_usernames={"usera@example.com"},
        aws_findings_data={
            "usera": {
                "mfa_active": True,
                "access_key_1_active": False,
                "has_any_key": True,
                "access_key_1_last_used_date": "2026-05-01T00:00:00+00:00",
            },
        },
        gcp_service_accounts_with_keys={},
        identity_map=identity_map,
    )
    inactive = [f for f in findings if f["finding_type"] == "INACTIVE_CREDENTIAL"]
    assert inactive[0]["detail"]["access_key_1_last_used_date"] == "2026-05-01T00:00:00+00:00"


def test_gcp_sa_key_sprawl_via_fixture(identity_map, gcp_key_sprawl_data):
    findings = run_diff(
        okta_valid_usernames=set(),
        aws_findings_data={},
        gcp_service_accounts_with_keys=gcp_key_sprawl_data,
        identity_map=identity_map,
    )
    sprawl = [f for f in findings if f["finding_type"] == "GCP_SA_KEY_SPRAWL"]
    assert len(sprawl) == 1
    assert sprawl[0]["identity"] == "orphan-sa"
    assert "fixture-key-001" in sprawl[0]["detail"]["key_ids"]


def test_finding_id_is_deterministic(identity_map):
    findings_run1 = run_diff(set(), {}, {}, identity_map)
    findings_run2 = run_diff(set(), {}, {}, identity_map)
    ids_run1 = {f["finding_id"] for f in findings_run1}
    ids_run2 = {f["finding_id"] for f in findings_run2}
    assert ids_run1 == ids_run2