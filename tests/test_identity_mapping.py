"""
test_identity_mapping.py — Validates IdentityMap's lookup and orphan-
detection logic in isolation from diff.py.
"""

import os
import pytest

from scripts.identity_map import IdentityMap

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture
def identity_map():
    return IdentityMap(map_path=os.path.join(FIXTURES_DIR, "identity_map_fixture.json"))


def test_is_orphaned_true_for_cloud_only_identity(identity_map):
    assert identity_map.is_orphaned("orphan-user") is True
    assert identity_map.is_orphaned("orphan-sa") is True


def test_is_orphaned_false_for_mapped_identity(identity_map):
    assert identity_map.is_orphaned("user-a") is False


def test_is_orphaned_false_for_unknown_identity(identity_map):
    assert identity_map.is_orphaned("nonexistent-identity") is False


def test_find_by_okta_username(identity_map):
    assert identity_map.find_by_okta_username("usera@example.com") == "user-a"
    assert identity_map.find_by_okta_username("nobody@example.com") is None


def test_find_by_aws_iam_user(identity_map):
    assert identity_map.find_by_aws_iam_user("orphanuser") == "orphan-user"
    assert identity_map.find_by_aws_iam_user("nonexistent") is None


def test_find_by_gcp_identity(identity_map):
    assert identity_map.find_by_gcp_identity(
        "orphan-sa@DENYLIST_ENTRY_28.iam.gserviceaccount.com"
    ) == "orphan-sa"
    assert identity_map.find_by_gcp_identity("nobody@DENYLIST_ENTRY_28.iam.gserviceaccount.com") is None