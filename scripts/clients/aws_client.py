"""
aws_client.py — Wraps AWS IAM to fetch MFA status and the credential
report. Returns normalized data so diff.py never needs to know AWS's
raw response shapes.
"""

import boto3
import csv
import io
import time

class AWSClient:
    def __init__(self, region: str):
        self.iam = boto3.client("iam", region_name=region)

    def get_users(self) -> list[str]:
        """Returns a list of all IAM usernames in the account."""
        usernames = []
        paginator = self.iam.get_paginator("list_users")
        for page in paginator.paginate():
            usernames.extend(u["UserName"] for u in page["Users"])
        return usernames

    def has_mfa(self, username: str) -> bool:
        """Returns True if the given IAM user has at least one MFA device."""
        response = self.iam.list_mfa_devices(UserName=username)
        return len(response["MFADevices"]) > 0

    def get_credential_report(self) -> list[dict]:
        """
        Generates (if needed) and fetches the IAM credential report,
        returning it as a list of dicts — one per user row.
        """
        for _ in range(10):
            status = self.iam.generate_credential_report()
            if status["State"] == "COMPLETE":
                break
            time.sleep(2)

        response = self.iam.get_credential_report()
        raw_csv = response["Content"].decode("utf-8")
        reader = csv.DictReader(io.StringIO(raw_csv))
        return list(reader)

    def get_access_key_ids(self, username: str) -> list[str]:
        """Returns all access key IDs for a given IAM user."""
        response = self.iam.list_access_keys(UserName=username)
        return [k["AccessKeyId"] for k in response["AccessKeyMetadata"]]

    def delete_access_key(self, username: str, access_key_id: str):
        """Permanently deletes an IAM access key. Irreversible — only call
        this for keys already confirmed inactive."""
        self.iam.delete_access_key(UserName=username, AccessKeyId=access_key_id)

    def get_findings_data(self) -> dict:
        """
        Returns normalized data diff.py needs:
        {
          "username": {
            "mfa_active": bool,
            "access_key_1_active": bool,
            "has_any_key": bool,
            "access_key_1_last_rotated": str,
            "access_key_1_last_used_date": str,
          },
          ...
        }
        MFA status and key existence are both checked live (list_mfa_devices,
        list_access_keys) rather than trusting the credential report alone —
        that report only refreshes once every 4 hours and can report stale
        data after a key has been deleted or MFA has been enrolled.
        access_key_1_last_rotated and access_key_1_last_used_date are both
        still sourced from the credential report, since neither rotation
        nor usage history is available via a faster API. last_rotated is
        creation/rotation time, not an occurrence signal for INACTIVE_
        CREDENTIAL — last_used_date is the closer proxy (ITDR Wave Sub-wave
        2: ledger.py only records a detection/write timestamp, not a real
        occurrence one, so this is threaded through as the best available
        occurrence proxy for this one finding type; see ITDR_WAVE_BUILD_LOG.md).
        Skips the <root_account> pseudo-user — not a real IAM identity
        and not something this project remediates.
        """
        report = self.get_credential_report()
        result = {}
        for row in report:
            username = row["user"]
            if username == "<root_account>":
                continue

            live_key_ids = self.get_access_key_ids(username)
            has_active_key = False
            if live_key_ids:
                has_active_key = row["access_key_1_active"] == "true"

            result[username] = {
                "mfa_active": self.has_mfa(username),
                "access_key_1_active": has_active_key,
                "has_any_key": bool(live_key_ids),
                "access_key_1_last_rotated": row["access_key_1_last_rotated"],
                "access_key_1_last_used_date": row["access_key_1_last_used_date"],
            }
        return result