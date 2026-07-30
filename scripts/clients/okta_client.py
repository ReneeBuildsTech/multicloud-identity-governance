"""
okta_client.py — Wraps the Okta Management API to fetch the current user
population. Returns a normalized list, decoupled from Okta's raw response
shape, so diff.py never needs to know Okta-specific field names.
"""

import os
import requests

class OktaClient:
    def __init__(self, token: str, org_url: str = None):
        self.token = token
        self.org_url = org_url or os.environ["OKTA_ORG_URL"]
        self.headers = {
            "Authorization": f"SSWS {self.token}",
            "Accept": "application/json",
        }

    def get_users(self) -> list[dict]:
        """
        Fetches all users from Okta, normalized to:
        [{"username": str, "status": str, "id": str}, ...]
        Handles pagination via the Link header (rel="next").
        """
        users = []
        url = f"{self.org_url}/api/v1/users"

        while url:
            response = requests.get(url, headers=self.headers, timeout=30)
            response.raise_for_status()
            page = response.json()

            for user in page:
                users.append({
                    "id": user["id"],
                    "username": user["profile"]["login"],
                    "status": user["status"],
                })

            # Okta pagination: next page URL comes from the Link header
            url = None
            link_header = response.headers.get("Link", "")
            for part in link_header.split(","):
                if 'rel="next"' in part:
                    url = part.split(";")[0].strip().strip("<>")

        return users

    def get_valid_usernames(self) -> set[str]:
        """
        Returns the set of usernames considered to have a valid Okta
        presence — ACTIVE and PROVISIONED are both treated as legitimate,
        non-orphaned states. PROVISIONED means the account exists and is
        mid-onboarding, not abandoned; only genuinely absent or terminal
        states (SUSPENDED, DEPROVISIONED) should read as "no Okta presence."
        """
        users = self.get_users()
        valid_statuses = {"ACTIVE", "PROVISIONED"}
        return {u["username"] for u in users if u["status"] in valid_statuses}