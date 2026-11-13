"""
config.py — Loads environment variables and resolves secrets from AWS
Secrets Manager at runtime. No secret values are ever written to disk.
"""

import os
import json
import boto3
from dotenv import load_dotenv

load_dotenv()

class Config:
    def __init__(self):
        # Non-secret environment values
        self.aws_region = os.environ["AWS_REGION"]
        self.aws_account_id = os.environ["AWS_ACCOUNT_ID"]
        self.s3_data_lake_bucket = os.environ["S3_DATA_LAKE_BUCKET"]
        self.sns_topic_arn = os.environ["SNS_TOPIC_ARN"]
        self.circuit_breaker_threshold = os.environ["CIRCUIT_BREAKER_THRESHOLD"]
        self.circuit_breaker_sns_topic_arn = os.environ["CIRCUIT_BREAKER_SNS_TOPIC_ARN"]
        self.log_review_sns_topic_arn = os.environ["LOG_REVIEW_SNS_TOPIC_ARN"]
        self.log_review_recurrence_threshold = os.environ.get("LOG_REVIEW_RECURRENCE_THRESHOLD", "3")
        self.log_review_volume_multiplier = os.environ.get("LOG_REVIEW_VOLUME_MULTIPLIER", "2.0")
        self.log_review_lookback_runs = os.environ.get("LOG_REVIEW_LOOKBACK_RUNS", "20")

        # --- Shared cross-project data lake export (ADR-008) ---
        self.shared_export_enabled = os.environ.get("SHARED_EXPORT_ENABLED", "true").lower() == "true"
        self.shared_data_lake_bucket = os.environ.get("SHARED_DATA_LAKE_BUCKET", "")
        self.heartbeat_max_hours = os.environ["HEARTBEAT_MAX_HOURS"]
        self.heartbeat_sns_topic_arn = os.environ["HEARTBEAT_SNS_TOPIC_ARN"]
        self.glue_database = os.environ["GLUE_DATABASE"]
        self.athena_results_bucket = os.environ["ATHENA_RESULTS_BUCKET"]
        self.gcp_lab_project_id = os.environ["GCP_LAB_PROJECT_ID"]
        self.gcp_hosting_project_id = os.environ["GCP_HOSTING_PROJECT_ID"]
        self.lab_admin_iam_user = os.environ["LAB_ADMIN_IAM_USER"]
        self.project_dir = os.environ["PROJECT_DIR"]
        self.log_dir = os.environ["LOG_DIR"]
        self.db_path = os.environ["DB_PATH"]

        # ARNs pointing at secrets — resolved to real values lazily, on demand
        self._okta_secret_arn = os.environ["OKTA_SECRET_ARN"]
        self._gcp_secret_arn = os.environ["GCP_SECRET_ARN"]

        self._secrets_client = boto3.client(
            "secretsmanager", region_name=self.aws_region
        )

        # Cache resolved secret values in memory only, never on disk
        self._okta_token = None
        self._gcp_wif_config = None

    def get_okta_token(self) -> str:
        if self._okta_token is None:
            response = self._secrets_client.get_secret_value(
                SecretId=self._okta_secret_arn
            )
            secret = json.loads(response["SecretString"])
            self._okta_token = secret["token"]
        return self._okta_token

    def get_gcp_wif_config(self) -> dict:
        if self._gcp_wif_config is None:
            response = self._secrets_client.get_secret_value(
                SecretId=self._gcp_secret_arn
            )
            self._gcp_wif_config = json.loads(response["SecretString"])
        return self._gcp_wif_config


config = Config()