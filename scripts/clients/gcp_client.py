"""
gcp_client.py — Wraps GCP Cloud Asset Inventory to fetch service account
and key metadata. Authenticates via the WIF config resolved through
Secrets Manager (config.get_gcp_wif_config()), not a service account
key file on disk.
"""

import json
import tempfile
import os
from google.cloud import asset_v1
from google.cloud import iam_admin_v1
import google.auth

class GCPClient:
    def __init__(self, wif_config: dict, project_id: str):
        self.project_id = project_id

        # google-auth libraries expect the WIF config as a file path,
        # not an in-memory dict — write to a temp file that's deleted
        # immediately after credentials are loaded, never left on disk
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as tmp:
            json.dump(wif_config, tmp)
            tmp_path = tmp.name

        try:
            credentials, _ = google.auth.load_credentials_from_file(tmp_path)
        finally:
            os.unlink(tmp_path)

        self.asset_client = asset_v1.AssetServiceClient(credentials=credentials)
        # ITDR Wave Sub-wave 4 (NHI governance): the direct IAM Admin API,
        # not Cloud Asset Inventory — asset_v1's SearchAllResources for
        # asset_type "iam.googleapis.com/ServiceAccount" was tried first
        # and found unworkable during this build (consistently timed out;
        # the direct API is what actually works — see
        # ITDR_WAVE_BUILD_LOG.md for the full investigation, including a
        # real IAM permission gap this uncovered on the reconciliation
        # engine's own service account).
        self.iam_client = iam_admin_v1.IAMClient(credentials=credentials)

    def get_service_accounts_with_keys(self) -> dict:
        """
        Returns {service_account_email: [{"key_type": str, "key_id": str}, ...]}
        for all service accounts in the project, using Cloud Asset Inventory.
        """
        parent = f"projects/{self.project_id}"
        request = asset_v1.SearchAllResourcesRequest(
            scope=parent,
            asset_types=["iam.googleapis.com/ServiceAccountKey"],
        )

        result = {}
        for resource in self.asset_client.search_all_resources(request=request):
            # Resource name format:
            # //iam.googleapis.com/projects/{project}/serviceAccounts/{email}/keys/{key_id}
            parts = resource.name.split("/")
            email = parts[parts.index("serviceAccounts") + 1]
            key_id = parts[parts.index("keys") + 1]
            key_type = "USER_MANAGED" if "USER_MANAGED" in str(resource.additional_attributes) else "SYSTEM_MANAGED"

            result.setdefault(email, []).append({
                "key_type": key_type,
                "key_id": key_id,
            })

        return result

    def list_service_accounts(self) -> set[str]:
        """
        Returns the set of live service account emails in the project, via
        the IAM Admin API (iam.googleapis.com), for the UNGOVERNED_SERVICE_ACCOUNT
        check (ITDR Wave Sub-wave 4) — mirrors okta_client.py's
        get_valid_usernames() shape (a live source-of-truth set), same
        pattern check_identity_map_drift() already uses for Okta.

        Requires roles/iam.securityReviewer (or equivalent
        iam.serviceAccounts.list) on the calling identity —
        roles/cloudasset.viewer alone (this project's only prior grant)
        does not cover this API surface. Confirmed the hard way during
        this build: the reconciliation engine's own service account
        (<service-account-name>) initially lacked this permission entirely — see
        ITDR_WAVE_BUILD_LOG.md.
        """
        request = iam_admin_v1.ListServiceAccountsRequest(
            name=f"projects/{self.project_id}"
        )
        return {sa.email for sa in self.iam_client.list_service_accounts(request=request)}

    def get_iam_policy_bindings(self) -> list[dict]:
        """
        Returns [{"resource": str, "member": str, "role": str}, ...] for
        every IAM policy binding Cloud Asset Inventory can see across all
        resource types in the project — the project's own top-level
        policy AND resource-level policies (e.g. who can impersonate one
        specific service account), for the OVERLY_PERMISSIVE_IAM_BINDING
        check (GCP coverage expansion, finding type 1).

        Uses search_all_iam_policies, not SearchAllResources —
        investigated live against <gcp-project-id> before writing this
        (see BUILD_LOG.md/HANDOFF.md): unlike list_service_accounts()
        above (which needed the direct IAM Admin API because CAI's
        SearchAllResources timed out for that resource type),
        search_all_iam_policies returned correct results quickly for
        this. Deliberately not filtered down to only the project's own
        policy — a broad role scoped to one resource (e.g.
        roles/iam.serviceAccountUser granted on a single service
        account) is still real risk, and the resource field lets a
        finding say exactly where the binding lives rather than
        collapsing everything into "the project".
        """
        parent = f"projects/{self.project_id}"
        request = asset_v1.SearchAllIamPoliciesRequest(scope=parent)

        bindings = []
        for result in self.asset_client.search_all_iam_policies(request=request):
            for binding in result.policy.bindings:
                for member in binding.members:
                    bindings.append({
                        "resource": result.resource,
                        "member": member,
                        "role": binding.role,
                    })
        return bindings

    def get_service_account_key_metadata(self) -> dict:
        """
        Returns {service_account_email: [{"key_id": str, "key_type": str,
        "created_at": str (ISO 8601)}, ...]} for every service account's
        keys, for the GCP_SA_KEY_ROTATION_DRIFT check (GCP coverage
        expansion, finding type 2).

        Uses the direct IAM Admin API (list_service_account_keys), not
        Cloud Asset Inventory — investigated live against <gcp-project-id>
        before writing this (see BUILD_LOG.md/HANDOFF.md):
        search_all_resources(asset_types=["iam.googleapis.com/
        ServiceAccountKey"]) — the same call get_service_accounts_with_keys()
        above already uses — returned ZERO results on this project, even
        for the two real SYSTEM_MANAGED keys confirmed to exist via a
        direct query. The direct API returned correct, fast results
        instead, same "CAI doesn't work well here, fall back to the
        direct API" pattern list_service_accounts() already established
        for a different resource type.

        No "last used" field exists anywhere in this API's response —
        confirmed empirically, not assumed (real per-key usage data
        would need Cloud Audit Logs analysis or IAM Recommender, a
        different API surface this project doesn't use and this session
        doesn't enable). created_at (valid_after_time) is the only real,
        available signal — that's what the rotation-drift check is
        genuinely scoped to.
        """
        result = {}
        for sa_email in self.list_service_accounts():
            request = iam_admin_v1.ListServiceAccountKeysRequest(
                name=f"projects/{self.project_id}/serviceAccounts/{sa_email}"
            )
            response = self.iam_client.list_service_account_keys(request=request)
            result[sa_email] = [
                {
                    "key_id": key.name.rsplit("/", 1)[-1],
                    "key_type": key.key_type.name,
                    "created_at": key.valid_after_time.isoformat(),
                }
                for key in response.keys
            ]
        return result