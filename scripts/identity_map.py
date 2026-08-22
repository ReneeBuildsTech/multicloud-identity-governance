"""
identity_map.py — Loads the static identity mapping table and exposes
lookup helpers for cross-system identity resolution.
"""

import json
import os

class IdentityMap:
    def __init__(self, map_path: str = None):
        if map_path is None:
            # Default: config/identity_map.json relative to project root
            project_dir = os.environ.get("PROJECT_DIR", ".")
            map_path = os.path.join(project_dir, "config", "identity_map.json")

        with open(map_path, "r") as f:
            self._map = json.load(f)

    def all_identities(self) -> dict:
        """Returns the full mapping table."""
        return self._map

    def get(self, canonical_id: str) -> dict:
        """Returns the mapping entry for a canonical identity, or None."""
        return self._map.get(canonical_id)

    def find_by_okta_username(self, okta_username: str) -> str | None:
        """Returns the canonical_id matching a given Okta username, or None."""
        for canonical_id, entry in self._map.items():
            if entry.get("okta_username") == okta_username:
                return canonical_id
        return None

    def find_by_aws_iam_user(self, aws_iam_user: str) -> str | None:
        """Returns the canonical_id matching a given AWS IAM username, or None."""
        for canonical_id, entry in self._map.items():
            if entry.get("aws_iam_user") == aws_iam_user:
                return canonical_id
        return None

    def find_by_gcp_identity(self, gcp_identity: str) -> str | None:
        """Returns the canonical_id matching a given GCP identity, or None."""
        for canonical_id, entry in self._map.items():
            if entry.get("gcp_identity") == gcp_identity:
                return canonical_id
        return None

    def is_orphaned(self, canonical_id: str, okta_valid_usernames: set[str]) -> bool:
        """
        Returns True if this identity has an AWS or GCP presence but no
        live Okta presence — the core ORPHANED_ACCOUNT condition.

        "No live Okta presence" covers two cases:
          - no okta_username is recorded in the mapping at all, or
          - an okta_username IS recorded, but it isn't in the live set of
            valid Okta usernames for this run (okta_client.get_valid_usernames()) —
            i.e. the account has been suspended/deprovisioned/deleted in Okta
            since the mapping was last updated.

        okta_valid_usernames must come from a live fetch each run. Checking
        only the static mapping file would miss real-time Okta deactivation —
        the mapping records that an identity *was* linked to an Okta account,
        not that the account is still active.
        """
        entry = self.get(canonical_id)
        if entry is None:
            return False
        has_cloud_presence = bool(entry.get("aws_iam_user")) or bool(entry.get("gcp_identity"))
        okta_username = entry.get("okta_username")
        has_live_okta_presence = bool(okta_username) and okta_username in okta_valid_usernames
        return has_cloud_presence and not has_live_okta_presence