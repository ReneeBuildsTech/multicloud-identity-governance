"""
test_ungoverned_service_accounts.py — Validates
check_ungoverned_service_accounts() (ITDR Wave Sub-wave 4, NHI governance).

Mirrors test_identity_map_drift.py's structure deliberately — this check
reuses that one's live-source-vs-static-map pattern (just the one-direction
UNMAPPED_LIVE_USER half, pointed at GCP service accounts instead of Okta
users), so its tests follow the same shape.
"""

import os
import pytest

from scripts.diff import check_ungoverned_service_accounts
from scripts.identity_map import IdentityMap

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture
def identity_map():
    return IdentityMap(map_path=os.path.join(FIXTURES_DIR, "identity_map_fixture.json"))


def test_no_finding_when_live_sa_is_already_mapped(identity_map):
    # orphan-sa@<gcp-project-id>.iam.gserviceaccount.com is the only mapped
    # gcp_identity in the fixture; if it's exactly the live set too,
    # nothing should be flagged as ungoverned (it may still be flagged as
    # ORPHANED_ACCOUNT by a different check — that's not this check's job).
    findings = check_ungoverned_service_accounts(
        {"orphan-sa@<gcp-project-id>.iam.gserviceaccount.com"}, identity_map
    )
    assert findings == []


def test_unmapped_live_service_account_flagged(identity_map):
    # A real, concrete case: <service-account-name> exists live in GCP but has no
    # identity_map.json entry — exactly the gap this check exists to catch.
    findings = check_ungoverned_service_accounts(
        {
            "orphan-sa@<gcp-project-id>.iam.gserviceaccount.com",
            "<service-account-name>@<gcp-project-id>.iam.gserviceaccount.com",
        },
        identity_map,
    )
    assert len(findings) == 1
    assert findings[0]["identity"] == "<service-account-name>@<gcp-project-id>.iam.gserviceaccount.com"
    assert findings[0]["finding_type"] == "UNGOVERNED_SERVICE_ACCOUNT"


def test_multiple_unmapped_service_accounts_all_flagged(identity_map):
    findings = check_ungoverned_service_accounts(
        {"sa-one@<gcp-project-id>.iam.gserviceaccount.com", "sa-two@<gcp-project-id>.iam.gserviceaccount.com"},
        identity_map,
    )
    identities = {f["identity"] for f in findings}
    assert identities == {
        "sa-one@<gcp-project-id>.iam.gserviceaccount.com",
        "sa-two@<gcp-project-id>.iam.gserviceaccount.com",
    }


def test_empty_live_set_produces_no_findings(identity_map):
    assert check_ungoverned_service_accounts(set(), identity_map) == []


def test_finding_detail_shape(identity_map):
    findings = check_ungoverned_service_accounts(
        {"<service-account-name>@<gcp-project-id>.iam.gserviceaccount.com"}, identity_map
    )
    assert findings[0]["detail"]["gcp_identity"] == "<service-account-name>@<gcp-project-id>.iam.gserviceaccount.com"
    assert "no entry in identity_map.json" in findings[0]["detail"]["reason"]


def test_finding_id_deterministic_across_calls(identity_map):
    live = {"<service-account-name>@<gcp-project-id>.iam.gserviceaccount.com"}
    findings_1 = check_ungoverned_service_accounts(live, identity_map)
    findings_2 = check_ungoverned_service_accounts(live, identity_map)
    assert findings_1[0]["finding_id"] == findings_2[0]["finding_id"]
