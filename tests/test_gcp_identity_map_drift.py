"""
test_gcp_identity_map_drift.py — Validates check_gcp_identity_map_drift()
(GCP coverage expansion, finding type 3).

Mirrors test_identity_map_drift.py's two-direction structure, but —
confirmed empirically before assuming symmetry — STALE_MAPPING and
UNMAPPED_LIVE_PRINCIPAL need two different real GCP data sources (see
diff.py's docstring). Real, live data proves both directions produce the
expected result on <gcp-project-id> today: zero stale mappings (this
project's only real gcp_identity was already fixed to match live data
in the finding-type-1 session) and exactly two unmapped live principals
(the human account owner and <service-account-name> itself). The STALE_MAPPING
positive case has no real example on this project right now — covered
via explicitly-labeled synthetic data instead, same honest-labeling
rationale every prior session in this effort used.
"""

import os
import pytest

from scripts.diff import check_gcp_identity_map_drift
from scripts.identity_map import IdentityMap
from scripts.config import config

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture
def identity_map():
    return IdentityMap(map_path=os.path.join(FIXTURES_DIR, "identity_map_fixture.json"))


@pytest.fixture
def real_identity_map():
    # The real config/identity_map.json, not the test fixture — used
    # specifically to prove this check against <gcp-project-id>'s actual
    # current mapping state, same "real config, real data" pairing this
    # session's investigation used.
    return IdentityMap()


# Structure captured from real output — asset_v1.AssetServiceClient.
# search_all_iam_policies() and iam_admin_v1.IAMClient.list_service_
# accounts(), both run against the lab project on 2026-09-17.
#
# These three constants back the three real_identity_map tests below,
# which load the actual config/identity_map.json (template-substituted
# with the real project ID at runtime — see the PII forward-fix). So the
# service-account email domains here are built from config.gcp_lab_
# project_id too, instead of a literal: a hardcoded placeholder domain
# would never match real_identity_map's resolved value and these tests
# would stop proving anything. The project number and AWS account ID in
# the WIF principal string are inert placeholders — never compared
# against anything, see test_principal_set_member_is_never_flagged_as_
# unmapped below — and the human owner's email is always the standing
# placeholder, never real, since identity_map.json has no entry for it
# either way.
_LAB_PROJECT = config.gcp_lab_project_id
REAL_MIG_LAB_SERVICE_ACCOUNTS = {
    f"<service-account-name>@{_LAB_PROJECT}.iam.gserviceaccount.com",
    f"orphan-svc@{_LAB_PROJECT}.iam.gserviceaccount.com",
}
REAL_MIG_LAB_BINDINGS = [
    {
        "resource": f"//iam.googleapis.com/projects/{_LAB_PROJECT}/serviceAccounts/<service-account-name>@{_LAB_PROJECT}.iam.gserviceaccount.com",
        "member": "principalSet://iam.googleapis.com/projects/000000000000/locations/global/workloadIdentityPools/mcig-aws-pool/attribute.account_id/123456789012",
        "role": "roles/iam.workloadIdentityUser",
    },
    {
        "resource": f"//cloudresourcemanager.googleapis.com/projects/{_LAB_PROJECT}",
        "member": f"serviceAccount:<service-account-name>@{_LAB_PROJECT}.iam.gserviceaccount.com",
        "role": "roles/cloudasset.viewer",
    },
    {
        "resource": f"//cloudresourcemanager.googleapis.com/projects/{_LAB_PROJECT}",
        "member": f"serviceAccount:<service-account-name>@{_LAB_PROJECT}.iam.gserviceaccount.com",
        "role": "roles/iam.securityReviewer",
    },
    {
        "resource": f"//cloudresourcemanager.googleapis.com/projects/{_LAB_PROJECT}",
        "member": "user:owner@example.com",
        "role": "roles/owner",
    },
]


def test_real_mig_lab_project_produces_zero_stale_mappings(real_identity_map):
    # orphan-svc (the real identity_map.json's only gcp_identity) was
    # already fixed in the finding-type-1 session to match the live SA
    # email exactly -- no real stale mapping exists on this project today.
    findings = check_gcp_identity_map_drift(
        REAL_MIG_LAB_SERVICE_ACCOUNTS, REAL_MIG_LAB_BINDINGS, real_identity_map
    )
    stale = [f for f in findings if f["detail"]["drift_type"] == "STALE_MAPPING"]
    assert stale == []


def test_real_mig_lab_project_flags_exactly_the_two_real_unmapped_principals(real_identity_map):
    findings = check_gcp_identity_map_drift(
        REAL_MIG_LAB_SERVICE_ACCOUNTS, REAL_MIG_LAB_BINDINGS, real_identity_map
    )
    unmapped = [f for f in findings if f["detail"]["drift_type"] == "UNMAPPED_LIVE_PRINCIPAL"]
    identities = {f["identity"] for f in unmapped}
    assert identities == {
        "owner@example.com",
        f"<service-account-name>@{_LAB_PROJECT}.iam.gserviceaccount.com",
    }


def test_principal_set_member_is_never_flagged_as_unmapped(real_identity_map):
    # The real WIF federation binding (principalSet://...) must never be
    # treated as an individual identity to map -- it describes an
    # external trust boundary, not something identity_map.json's schema
    # can represent.
    findings = check_gcp_identity_map_drift(
        REAL_MIG_LAB_SERVICE_ACCOUNTS, REAL_MIG_LAB_BINDINGS, real_identity_map
    )
    flagged_identities = {f["identity"] for f in findings}
    assert not any("workloadIdentityPools" in i for i in flagged_identities)


def test_stale_mapping_flagged_when_mapped_sa_no_longer_live(identity_map):
    # Explicitly synthetic -- see module docstring: no real stale mapping
    # exists on <gcp-project-id> today to test this against.
    findings = check_gcp_identity_map_drift(
        live_gcp_service_accounts=set(),  # orphan-sa (the fixture's mapped SA) no longer live
        gcp_iam_bindings=[],
        identity_map=identity_map,
    )
    stale = [f for f in findings if f["detail"]["drift_type"] == "STALE_MAPPING"]
    assert len(stale) == 1
    assert stale[0]["identity"] == "orphan-sa"
    assert stale[0]["detail"]["mapped_gcp_identity"] == "orphan-sa@<gcp-project-id>.iam.gserviceaccount.com"


def test_no_stale_mapping_when_mapped_sa_still_live(identity_map):
    findings = check_gcp_identity_map_drift(
        live_gcp_service_accounts={"orphan-sa@<gcp-project-id>.iam.gserviceaccount.com"},
        gcp_iam_bindings=[],
        identity_map=identity_map,
    )
    stale = [f for f in findings if f["detail"]["drift_type"] == "STALE_MAPPING"]
    assert stale == []


def test_unmapped_live_principal_flagged(identity_map):
    findings = check_gcp_identity_map_drift(
        live_gcp_service_accounts=set(),
        gcp_iam_bindings=[
            {"resource": "r1", "member": "serviceAccount:new-sa@<gcp-project-id>.iam.gserviceaccount.com", "role": "roles/editor"}
        ],
        identity_map=identity_map,
    )
    unmapped = [f for f in findings if f["detail"]["drift_type"] == "UNMAPPED_LIVE_PRINCIPAL"]
    assert len(unmapped) == 1
    assert unmapped[0]["identity"] == "new-sa@<gcp-project-id>.iam.gserviceaccount.com"


def test_mapped_principal_is_not_flagged_as_unmapped(identity_map):
    # orphan-sa is the fixture's one mapped gcp_identity.
    findings = check_gcp_identity_map_drift(
        live_gcp_service_accounts=set(),
        gcp_iam_bindings=[
            {"resource": "r1", "member": "serviceAccount:orphan-sa@<gcp-project-id>.iam.gserviceaccount.com", "role": "roles/editor"}
        ],
        identity_map=identity_map,
    )
    unmapped = [f for f in findings if f["detail"]["drift_type"] == "UNMAPPED_LIVE_PRINCIPAL"]
    assert unmapped == []


def test_group_and_domain_member_types_are_never_flagged(identity_map):
    # live_gcp_service_accounts includes the fixture's mapped orphan-sa
    # so this test isolates member-type handling only, not stale-mapping
    # behavior (covered separately above).
    findings = check_gcp_identity_map_drift(
        live_gcp_service_accounts={"orphan-sa@<gcp-project-id>.iam.gserviceaccount.com"},
        gcp_iam_bindings=[
            {"resource": "r1", "member": "group:some-group@example.com", "role": "roles/editor"},
            {"resource": "r2", "member": "domain:example.com", "role": "roles/viewer"},
        ],
        identity_map=identity_map,
    )
    assert findings == []


def test_empty_input_produces_no_findings(identity_map):
    # live_gcp_service_accounts includes the fixture's mapped orphan-sa
    # so "empty input" here means no bindings, not an incidental
    # stale-mapping finding from an empty SA set.
    assert check_gcp_identity_map_drift(
        {"orphan-sa@<gcp-project-id>.iam.gserviceaccount.com"}, [], identity_map
    ) == []


def test_finding_id_deterministic_across_calls(identity_map):
    # Uses the same stale-mapping-producing input as the synthetic test
    # above (live_gcp_service_accounts=set() means orphan-sa, the
    # fixture's mapped SA, is no longer live) so there's an actual
    # finding_id to compare, not just two empty lists.
    findings_1 = check_gcp_identity_map_drift(set(), [], identity_map)
    findings_2 = check_gcp_identity_map_drift(set(), [], identity_map)
    assert len(findings_1) == 1
    assert findings_1[0]["finding_id"] == findings_2[0]["finding_id"]
