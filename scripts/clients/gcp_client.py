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