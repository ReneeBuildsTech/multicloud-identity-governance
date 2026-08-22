"""
test_shared_export.py — Validates S3Ingest.export_to_shared_lake(): the
okta_username resolution, the toggle/config guards, and dead-letter
handling on failure.
"""

import json
import os
import pytest
from unittest.mock import patch, MagicMock

from scripts.identity_map import IdentityMap

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture
def identity_map():
    return IdentityMap(map_path=os.path.join(FIXTURES_DIR, "identity_map_fixture.json"))


@pytest.fixture
def ingest():
    with patch("scripts.s3_ingest.boto3.client") as mock_boto_client, \
         patch("scripts.config.config") as mock_config:
        mock_boto_client.return_value = MagicMock()
        mock_config.shared_export_enabled = True
        mock_config.shared_data_lake_bucket = "fake-shared-siem-bucket"
        mock_config.aws_region = "us-east-1"
        mock_config.s3_data_lake_bucket = "fake-own-bucket"
        mock_config.log_review_recurrence_threshold = "3"
        mock_config.log_review_volume_multiplier = "2.0"
        mock_config.log_review_lookback_runs = "20"
        mock_config.log_dir = "/tmp"

        from scripts.s3_ingest import S3Ingest
        instance = S3Ingest()
        instance._test_s3 = instance.s3
        yield instance


def make_finding(finding_id, finding_type, identity, detail=None):
    return {
        "finding_id": finding_id,
        "finding_type": finding_type,
        "identity": identity,
        "detail": detail or {},
        "run_timestamp": "2026-08-03T12:00:00+00:00",
        "remediated": 0,
    }


def test_okta_username_resolved_for_mapped_identity(ingest, identity_map):
    findings = [make_finding("f1", "MISSING_MFA", "user-a")]

    with patch("scripts.s3_ingest.config") as mock_config:
        mock_config.shared_export_enabled = True
        mock_config.shared_data_lake_bucket = "fake-shared-siem-bucket"
        mock_config.log_dir = "/tmp"
        ingest.export_to_shared_lake("2026-08-03T12:00:00+00:00", findings, identity_map)

    body = ingest._test_s3.put_object.call_args.kwargs["Body"].decode("utf-8")
    record = json.loads(body)
    assert record["okta_username"] == "usera@example.com"


def test_okta_username_null_for_unmapped_identity(ingest, identity_map):
    # orphan-user has no okta_username in the fixture at all
    findings = [make_finding("f2", "ORPHANED_ACCOUNT", "orphan-user")]

    with patch("scripts.s3_ingest.config") as mock_config:
        mock_config.shared_export_enabled = True
        mock_config.shared_data_lake_bucket = "fake-shared-siem-bucket"
        mock_config.log_dir = "/tmp"
        ingest.export_to_shared_lake("2026-08-03T12:00:00+00:00", findings, identity_map)

    body = ingest._test_s3.put_object.call_args.kwargs["Body"].decode("utf-8")
    record = json.loads(body)
    assert record["okta_username"] is None


def test_unmapped_live_user_drift_uses_identity_as_okta_username(ingest, identity_map):
    # For this specific drift case, `identity` IS already the raw live
    # okta username per check_identity_map_drift's design.
    findings = [make_finding(
        "f3", "IDENTITY_MAP_DRIFT", "newhire@example.com",
        detail={"drift_type": "UNMAPPED_LIVE_USER"},
    )]

    with patch("scripts.s3_ingest.config") as mock_config:
        mock_config.shared_export_enabled = True
        mock_config.shared_data_lake_bucket = "fake-shared-siem-bucket"
        mock_config.log_dir = "/tmp"
        ingest.export_to_shared_lake("2026-08-03T12:00:00+00:00", findings, identity_map)

    body = ingest._test_s3.put_object.call_args.kwargs["Body"].decode("utf-8")
    record = json.loads(body)
    assert record["okta_username"] == "newhire@example.com"


def test_export_skipped_when_disabled(ingest, identity_map):
    findings = [make_finding("f1", "MISSING_MFA", "user-a")]

    with patch("scripts.s3_ingest.config") as mock_config:
        mock_config.shared_export_enabled = False
        result = ingest.export_to_shared_lake("2026-08-03T12:00:00+00:00", findings, identity_map)

    assert result is None
    ingest._test_s3.put_object.assert_not_called()


def test_export_skipped_when_bucket_unconfigured(ingest, identity_map):
    findings = [make_finding("f1", "MISSING_MFA", "user-a")]

    with patch("scripts.s3_ingest.config") as mock_config:
        mock_config.shared_export_enabled = True
        mock_config.shared_data_lake_bucket = ""
        result = ingest.export_to_shared_lake("2026-08-03T12:00:00+00:00", findings, identity_map)

    assert result is None
    ingest._test_s3.put_object.assert_not_called()


def test_export_skipped_when_no_identity_map(ingest):
    findings = [make_finding("f1", "MISSING_MFA", "user-a")]

    with patch("scripts.s3_ingest.config") as mock_config:
        mock_config.shared_export_enabled = True
        mock_config.shared_data_lake_bucket = "fake-shared-siem-bucket"
        result = ingest.export_to_shared_lake("2026-08-03T12:00:00+00:00", findings, identity_map=None)

    assert result is None
    ingest._test_s3.put_object.assert_not_called()


def test_export_failure_is_deadlettered_not_raised(ingest, identity_map, tmp_path):
    findings = [make_finding("f1", "MISSING_MFA", "user-a")]
    ingest._test_s3.put_object.side_effect = Exception("bucket unreachable")

    with patch("scripts.s3_ingest.config") as mock_config:
        mock_config.shared_export_enabled = True
        mock_config.shared_data_lake_bucket = "fake-shared-siem-bucket"
        mock_config.log_dir = str(tmp_path)

        # should not raise
        result = ingest.export_to_shared_lake("2026-08-03T12:00:00+00:00", findings, identity_map)

    assert result is None
    deadletter_path = tmp_path / "deadletter_shared_export.jsonl"
    assert deadletter_path.exists()
    entry = json.loads(deadletter_path.read_text().splitlines()[0])
    assert entry["record_count"] == 1
    assert "bucket unreachable" in entry["error"]


def test_detail_field_is_json_string_in_export(ingest, identity_map):
    findings = [make_finding("f1", "GCP_SA_KEY_SPRAWL", "orphan-sa", detail={"key_ids": ["k1"]})]

    with patch("scripts.s3_ingest.config") as mock_config:
        mock_config.shared_export_enabled = True
        mock_config.shared_data_lake_bucket = "fake-shared-siem-bucket"
        mock_config.log_dir = "/tmp"
        ingest.export_to_shared_lake("2026-08-03T12:00:00+00:00", findings, identity_map)

    body = ingest._test_s3.put_object.call_args.kwargs["Body"].decode("utf-8")
    record = json.loads(body)
    # detail must be a JSON *string* (matching the Glue table's string
    # column type), not a nested object
    assert isinstance(record["detail"], str)
    assert json.loads(record["detail"]) == {"key_ids": ["k1"]}


def test_s3_key_uses_source_partition_convention(ingest, identity_map):
    findings = [make_finding("f1", "MISSING_MFA", "user-a")]

    with patch("scripts.s3_ingest.config") as mock_config:
        mock_config.shared_export_enabled = True
        mock_config.shared_data_lake_bucket = "fake-shared-siem-bucket"
        mock_config.log_dir = "/tmp"
        ingest.export_to_shared_lake("2026-08-03T12:00:00+00:00", findings, identity_map)

    call_kwargs = ingest._test_s3.put_object.call_args.kwargs
    assert call_kwargs["Bucket"] == "fake-shared-siem-bucket"
    assert call_kwargs["Key"].startswith("source=mcig_governance/year=2026/month=08/day=03/")
