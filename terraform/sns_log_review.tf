# ── Automated Log Review SNS Topic (Phase 6) ──────────────────────────────────
# Distinct topic for s3_ingest.py's review_run() alerts (recurring
# unresolved findings, run-to-run volume anomalies) — deliberately separate
# from the general findings topic and the circuit-breaker topic, same
# reasoning as ADR-007's circuit-breaker topic: a distinct alert type can't
# be silently absorbed into normal findings-alert noise or filtered the
# same way.
#
# NOTE: I don't have visibility into whichever .tf file declares your
# existing SNS_TOPIC_ARN / CIRCUIT_BREAKER_SNS_TOPIC_ARN /
# HEARTBEAT_SNS_TOPIC_ARN topics — neither gcp_main.tf nor wif_main.tf
# contains them, both are GCP-side (Phase 5 hosting + the AWS-account WIF
# pool). Move this resource into that file so it's not a stray orphaned
# root of its own.

# Remove this variable block if var.alert_email is already declared
# elsewhere in your terraform (it almost certainly is, for the other 3
# topics) — Terraform will error on a duplicate declaration.
variable "alert_email" {
  description = "Email address for SNS alert subscriptions"
  type        = string
}

resource "aws_sns_topic" "log_review" {
  name = "mcig-log-review"

  tags = {
    project    = "mcig"
    phase      = "6"
    managed_by = "terraform"
  }
}

resource "aws_sns_topic_subscription" "log_review_email" {
  topic_arn = aws_sns_topic.log_review.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

output "log_review_sns_topic_arn" {
  value       = aws_sns_topic.log_review.arn
  description = "ARN for LOG_REVIEW_SNS_TOPIC_ARN in .env"
}

# ── IAM reminder ────────────────────────────────────────────────────────────
# Whatever IAM role/policy currently grants sns:Publish on SNS_TOPIC_ARN and
# CIRCUIT_BREAKER_SNS_TOPIC_ARN for the reconciliation engine's execution
# role needs this topic's ARN added to its Resource list too — I don't have
# that policy file, so this isn't done for you. Search your terraform for
# "sns:Publish" to find it.
