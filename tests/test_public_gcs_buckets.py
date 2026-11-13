"""
test_public_gcs_buckets.py — Validates check_public_gcs_buckets() (GCP
coverage expansion, finding type 4, the last of the 4 locked-in finding
types for this effort).

Unlike every other test file in this effort, EVERYTHING here is
synthetic. Confirmed before writing any code (see diff.py's own
docstring and HANDOFF.md): <gcp-project-id> has zero real GCS buckets today
(gcloud storage buckets list, gsutil ls, and Cloud Asset Inventory's own
search_all_resources for storage.googleapis.com/Bucket all returned
empty, with the Storage API confirmed enabled — a genuine "nothing
here", not a permission gap). Explicit decision: build the real, correct
logic and prove it against clearly-labeled synthetic fixture data rather
than create a real public bucket just to have something to point this
at (this repo's own BUILD_LOG.md documents a real incident from
public-bucket exposure before).

Bucket resource names below follow GCS's real, documented resource-name
convention (//storage.googleapis.com/projects/_/buckets/<name>), even
though no such resource actually exists on this project.
"""

from scripts.diff import check_public_gcs_buckets


def _bucket_binding(bucket_name: str, member: str, role: str) -> dict:
    return {
        "resource": f"//storage.googleapis.com/projects/_/buckets/{bucket_name}",
        "member": member,
        "role": role,
    }


def test_all_users_binding_is_flagged():
    findings = check_public_gcs_buckets([
        _bucket_binding("synthetic-public-bucket", "allUsers", "roles/storage.objectViewer"),
    ])
    assert len(findings) == 1
    finding = findings[0]
    assert finding["finding_type"] == "PUBLIC_GCS_BUCKET"
    assert finding["identity"] == "synthetic-public-bucket"
    assert finding["detail"]["member"] == "allUsers"
    assert finding["detail"]["role"] == "roles/storage.objectViewer"
    assert finding["detail"]["bucket"] == "synthetic-public-bucket"


def test_all_authenticated_users_binding_is_flagged():
    findings = check_public_gcs_buckets([
        _bucket_binding("synthetic-internal-exposed-bucket", "allAuthenticatedUsers", "roles/storage.objectViewer"),
    ])
    assert len(findings) == 1
    assert findings[0]["detail"]["member"] == "allAuthenticatedUsers"


def test_narrow_role_to_allusers_is_still_flagged():
    # Deliberately distinct from OVERLY_PERMISSIVE_IAM_BINDING: this
    # check cares about WHO (allUsers), not WHICH role. A read-only role
    # is not in OVERLY_PERMISSIVE_ROLES at all, but granting it to
    # allUsers is still a real public-exposure finding here.
    findings = check_public_gcs_buckets([
        _bucket_binding("synthetic-bucket", "allUsers", "roles/storage.objectViewer"),
    ])
    assert len(findings) == 1


def test_admin_role_to_allusers_is_flagged_here_too():
    # The extreme edge case where this check and OVERLY_PERMISSIVE_IAM_BINDING
    # would both fire on the same underlying binding -- expected,
    # complementary overlap, not deduplicated (see diff.py's docstring).
    findings = check_public_gcs_buckets([
        _bucket_binding("synthetic-bucket", "allUsers", "roles/storage.admin"),
    ])
    assert len(findings) == 1


def test_non_public_member_is_not_flagged():
    findings = check_public_gcs_buckets([
        _bucket_binding("synthetic-private-bucket", "serviceAccount:sa@<gcp-project-id>.iam.gserviceaccount.com", "roles/storage.objectViewer"),
        _bucket_binding("synthetic-private-bucket", "user:someone@example.com", "roles/storage.objectAdmin"),
    ])
    assert findings == []


def test_non_bucket_resource_with_public_member_is_not_flagged():
    # Deliberately scoped to GCS buckets only -- a public binding on a
    # different resource type (project, service account) is out of this
    # check's scope, even though it uses the same allUsers/
    # allAuthenticatedUsers member concept.
    findings = check_public_gcs_buckets([
        {
            "resource": "//cloudresourcemanager.googleapis.com/projects/<gcp-project-id>",
            "member": "allUsers",
            "role": "roles/viewer",
        },
        {
            "resource": "//iam.googleapis.com/projects/<gcp-project-id>/serviceAccounts/some-sa@<gcp-project-id>.iam.gserviceaccount.com",
            "member": "allAuthenticatedUsers",
            "role": "roles/iam.serviceAccountUser",
        },
    ])
    assert findings == []


def test_multiple_public_bindings_on_different_buckets_each_produce_a_finding():
    findings = check_public_gcs_buckets([
        _bucket_binding("bucket-one", "allUsers", "roles/storage.objectViewer"),
        _bucket_binding("bucket-two", "allAuthenticatedUsers", "roles/storage.objectViewer"),
    ])
    assert {f["identity"] for f in findings} == {"bucket-one", "bucket-two"}


def test_real_mig_lab_project_produces_zero_findings_since_no_bucket_exists(): # noqa: E501
    # Structure captured from real output -- confirmed 2026-09-17: the lab
    # project's only IAM bindings (project + one service account, no
    # bucket at all). Identifiers replaced with placeholders below.
    real_mig_lab_bindings = [
        {
            "resource": "//iam.googleapis.com/projects/<gcp-project-id>/serviceAccounts/<service-account-name>@<gcp-project-id>.iam.gserviceaccount.com",
            "member": "principalSet://iam.googleapis.com/projects/000000000000/locations/global/workloadIdentityPools/mcig-aws-pool/attribute.account_id/123456789012",
            "role": "roles/iam.workloadIdentityUser",
        },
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
    ]
    assert check_public_gcs_buckets(real_mig_lab_bindings) == []


def test_empty_input_produces_no_findings():
    assert check_public_gcs_buckets([]) == []


def test_finding_id_deterministic_across_calls():
    bindings = [_bucket_binding("synthetic-public-bucket", "allUsers", "roles/storage.objectViewer")]
    findings_1 = check_public_gcs_buckets(bindings)
    findings_2 = check_public_gcs_buckets(bindings)
    assert findings_1[0]["finding_id"] == findings_2[0]["finding_id"]
