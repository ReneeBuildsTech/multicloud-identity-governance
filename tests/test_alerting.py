"""
test_alerting.py — Validates publish_with_deadletter(): successful
publishes pass through cleanly, failures are caught, logged, and written
to a local dead-letter file instead of propagating or being lost silently.
"""

import json
import os
import tempfile
import pytest
from unittest.mock import MagicMock

from scripts.alerting import publish_with_deadletter


@pytest.fixture
def temp_log_dir():
    with tempfile.TemporaryDirectory() as d:
        yield d


def test_successful_publish_returns_true_no_deadletter_written(temp_log_dir):
    sns = MagicMock()
    result = publish_with_deadletter(sns, "arn:fake:topic", "subj", "body", temp_log_dir)

    assert result is True
    sns.publish.assert_called_once_with(TopicArn="arn:fake:topic", Subject="subj", Message="body")
    assert not os.path.exists(os.path.join(temp_log_dir, "deadletter_alerts.jsonl"))


def test_failed_publish_returns_false_and_writes_deadletter(temp_log_dir):
    sns = MagicMock()
    sns.publish.side_effect = Exception("SNS unreachable")

    result = publish_with_deadletter(sns, "arn:fake:topic", "subj", "body", temp_log_dir)

    assert result is False
    deadletter_path = os.path.join(temp_log_dir, "deadletter_alerts.jsonl")
    assert os.path.exists(deadletter_path)

    with open(deadletter_path) as f:
        entry = json.loads(f.readline())
    assert entry["topic_arn"] == "arn:fake:topic"
    assert entry["subject"] == "subj"
    assert entry["message"] == "body"
    assert "SNS unreachable" in entry["error"]


def test_failed_publish_does_not_raise(temp_log_dir):
    sns = MagicMock()
    sns.publish.side_effect = Exception("boom")
    # Should not raise — a dead SNS topic can't be allowed to crash a run
    # that's mid-way through reporting real findings
    publish_with_deadletter(sns, "arn:fake:topic", "subj", "body", temp_log_dir)


def test_multiple_failures_append_not_overwrite(temp_log_dir):
    sns = MagicMock()
    sns.publish.side_effect = Exception("fail")

    publish_with_deadletter(sns, "arn:1", "subj1", "body1", temp_log_dir)
    publish_with_deadletter(sns, "arn:2", "subj2", "body2", temp_log_dir)

    deadletter_path = os.path.join(temp_log_dir, "deadletter_alerts.jsonl")
    with open(deadletter_path) as f:
        lines = f.readlines()
    assert len(lines) == 2
