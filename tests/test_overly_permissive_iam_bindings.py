"""
test_overly_permissive_iam_bindings.py — Validates
check_overly_permissive_iam_bindings() (GCP coverage expansion, finding
type 1).

Mirrors test_ungoverned_service_accounts.py's structure deliberately —
same fixtures/, same "one real concrete case plus targeted edge cases"
shape.
"""

import os
import pytest

from scripts.diff import check_overly_permissive_iam_bindings
from scripts.identity_map import IdentityMap

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture
def identity_map():
    return IdentityMap(map_path=os.path.join(FIXTURES_DIR, "identity_map_fixture.json"))


# Structure captured from real output — gcloud projects get-iam-policy
# and asset_v1.AssetServiceClient.search_all_iam_policies(), both run
# against the lab project on 2026-09-17. Identifiers (project ID,
# project number, account emails) replaced with placeholders below.
REAL_MIG_LAB_BINDINGS = [
    {
        "resource": "//cloudresourcemanager.googleapis.com/projects/<gcp-project-id>",
        "member": "serviceAccount:<service-account-name>@<gcp-project-id>.iam.gserviceaccount.com",
        "role": "roles/cloudasset.viewer",
    },
    {
        "resource": "//cloudresourcemanager.googleapis.com/projects/<gcp-project-id>",
        "member": "serviceAccount:<service-account-name>@<gcp-project-id>.iam.gserviceaccount.com",
        "role": "roles/iam.securityReviewer",
    },
    {
        "resource": "//cloudresourcemanager.googleapis.com/projects/<gcp-project-id>",
        "member": "user:owner@example.com",
        "role": "roles/owner",
    },
    {
        "resource": "//iam.googleapis.com/projects/<gcp-project-id>/serviceAccounts/<service-account-name>@<gcp-project-id>.iam.gserviceaccount.com",
        "member": "principalSet://iam.googleapis.com/projects/000000000000/locations/global/workloadIdentityPools/mcig-aws-pool/attribute.account_id/123456789012",
        "role": "roles/iam.workloadIdentityUser",
    },
]


def test_real_mig_lab_project_flags_only_the_real_owner_binding(identity_map):
    # The real project has exactly one overly-permissive binding today:
    # the human account owner holding roles/owner. <service-account-name>'s own
    # two narrow roles and its workloadIdentityUser binding on itself
    # must NOT be flagged.
    findings = check_overly_permissive_iam_bindings(REAL_MIG_LAB_BINDINGS, identity_map)

    assert len(findings) == 1
    finding = findings[0]
    assert finding["finding_type"] == "OVERLY_PERMISSIVE_IAM_BINDING"
    # No identity_map.json entry maps the project owner's own human GCP
    # identity (that map is oriented around service accounts + the Okta/
    # AWS drift fixtures) — falling back to the raw identity is the
    # correct, expected outcome here, not a bug.
    assert finding["identity"] == "owner@example.com"
    assert finding["detail"]["bindings"] == [
        {
            "resource": "//cloudresourcemanager.googleapis.com/projects/<gcp-project-id>",
            "role": "roles/owner",
            "gcp_identity": "owner@example.com",
        }
    ]


def test_narrow_roles_never_flagged(identity_map):
    narrow_only = [b for b in REAL_MIG_LAB_BINDINGS if b["role"] != "roles/owner"]
    assert check_overly_permissive_iam_bindings(narrow_only, identity_map) == []


def test_mapped_service_account_resolves_to_canonical_id(identity_map):
    # orphan-sa is the fixture's one mapped gcp_identity.
    findings = check_overly_permissive_iam_bindings(
        [{
            "resource": "//cloudresourcemanager.googleapis.com/projects/<gcp-project-id>",
            "member": "serviceAccount:orphan-sa@<gcp-project-id>.iam.gserviceaccount.com",
            "role": "roles/editor",
        }],
        identity_map,
    )
    assert len(findings) == 1
    assert findings[0]["identity"] == "orphan-sa"


def test_multiple_bindings_for_same_identity_are_aggregated_into_one_finding(identity_map):
    findings = check_overly_permissive_iam_bindings(
        [
            {
                "resource": "//cloudresourcemanager.googleapis.com/projects/<gcp-project-id>",
                "member": "serviceAccount:orphan-sa@<gcp-project-id>.iam.gserviceaccount.com",
                "role": "roles/owner",
            },
            {
                "resource": "//iam.googleapis.com/projects/<gcp-project-id>/serviceAccounts/other-sa@<gcp-project-id>.iam.gserviceaccount.com",
                "member": "serviceAccount:orphan-sa@<gcp-project-id>.iam.gserviceaccount.com",
                "role": "roles/iam.serviceAccountTokenCreator",
            },
        ],
        identity_map,
    )
    assert len(findings) == 1
    assert len(findings[0]["detail"]["bindings"]) == 2
    assert {b["role"] for b in findings[0]["detail"]["bindings"]} == {
        "roles/owner", "roles/iam.serviceAccountTokenCreator",
    }


def test_service_account_impersonation_roles_flagged(identity_map):
    # No real live example of this branch exists in <gcp-project-id> today
    # (see test above) -- covered here explicitly rather than left
    # unverified, same "cover the branch real data can't exercise"
    # rationale ciem-engine's sessions used for their own synthetic-case
    # tests.
    for role in ("roles/iam.serviceAccountUser", "roles/iam.serviceAccountTokenCreator"):
        findings = check_overly_permissive_iam_bindings(
            [{"resource": "some-resource", "member": "user:someone@example.com", "role": role}],
            identity_map,
        )
        assert len(findings) == 1
        assert findings[0]["detail"]["bindings"][0]["role"] == role


def test_empty_bindings_produce_no_findings(identity_map):
    assert check_overly_permissive_iam_bindings([], identity_map) == []


def test_finding_id_deterministic_across_calls(identity_map):
    findings_1 = check_overly_permissive_iam_bindings(REAL_MIG_LAB_BINDINGS, identity_map)
    findings_2 = check_overly_permissive_iam_bindings(REAL_MIG_LAB_BINDINGS, identity_map)
    assert findings_1[0]["finding_id"] == findings_2[0]["finding_id"]
