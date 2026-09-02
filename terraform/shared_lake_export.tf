# ── Shared Cross-Project Data Lake Export (ADR-008) ────────────────────────────
# Adds a new Glue table, okta_siem_db.mcig_governance_findings, to the
# EXISTING shared catalog/bucket owned by project-3-okta-siem-stage2's
# terraform state — not this project's. We reference that bucket via a data
# source (read-only lookup by name) rather than a resource, since we don't
# own it and shouldn't manage its lifecycle from here. The Glue database
# (okta_siem_db) already exists too — Glue Data Catalog is account/region-
# global, so we just reference it by its literal name; no data source
# needed for that part.
#
# IAM note: this project's execution identity (DENYLIST_ENTRY_27) writes here via its
# existing AdministratorAccess grant (see ADR-008's consequences section) —
# no new IAM resource is added here. The org-siem-logs bucket policy is
# owned by the other project's terraform and intentionally not touched.

data "aws_s3_bucket" "org_siem_logs" {
  bucket = var.shared_siem_bucket_name
}

resource "aws_glue_catalog_table" "mcig_governance_findings" {
  name          = "mcig_governance_findings"
  database_name = "okta_siem_db"
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    "classification"            = "json"
    "projection.enabled"        = "true"
    "projection.year.type"      = "integer"
    "projection.year.range"     = "2024,2030"
    "projection.month.type"     = "integer"
    "projection.month.range"    = "1,12"
    "projection.month.digits"   = "2"
    "projection.day.type"       = "integer"
    "projection.day.range"      = "1,31"
    "projection.day.digits"     = "2"
    "storage.location.template" = "s3://${data.aws_s3_bucket.org_siem_logs.bucket}/source=mcig_governance/year=$${year}/month=$${month}/day=$${day}/"
  }

  storage_descriptor {
    location      = "s3://${data.aws_s3_bucket.org_siem_logs.bucket}/source=mcig_governance/"
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat"

    ser_de_info {
      serialization_library = "org.openx.data.jsonserde.JsonSerDe"
    }

    # Mirrors this project's own mcig_findings_db.findings Athena schema
    # (Handoff v5 §4), plus okta_username for cross-project join.
    columns {
      name = "run_timestamp"
      type = "string"
    }
    columns {
      name = "finding_id"
      type = "string"
    }
    columns {
      name = "finding_type"
      type = "string"
    }
    columns {
      name = "identity"
      type = "string"
    }
    columns {
      name = "okta_username"
      type = "string"
    }
    columns {
      name = "detail"
      type = "string" # JSON blob, same pattern as this project's own table
    }
    columns {
      name = "remediated"
      type = "int"
    }
  }

  partition_keys {
    name = "year"
    type = "int"
  }
  partition_keys {
    name = "month"
    type = "int"
  }
  partition_keys {
    name = "day"
    type = "int"
  }
}

# ── ITDR Wave Sub-wave 3: iam-auditor-ai's Glue table, same shared catalog ─────
# Makes iam-auditor-ai's existing S3 export (source=iam-auditor/...,
# already being written by that repo's reporter.py::ship_to_s3() — see
# that repo's own terraform, this project doesn't own or apply it) queryable
# via Athena, the prerequisite for the cross-project correlation dashboard.
#
# DELIBERATELY A DIFFERENT ROW SHAPE FROM mcig_governance_findings ABOVE —
# not an inconsistency, a documented decision. This project's own export
# (export_to_shared_lake() in s3_ingest.py) writes JSON Lines, one finding
# per line, matching this table's one-row-per-finding schema directly.
# iam-auditor-ai's ship_to_s3() writes one JSON object per S3 key, with
# `findings` as a NESTED ARRAY inside it — confirmed by reading a real
# report file, not assumed. Changing iam-auditor-ai's export format to
# match MIG's JSONL convention was considered and explicitly rejected for
# this sub-wave (out of scope per the instruction that scoped this table:
# reuse the existing format, don't modify reporter.py to fit a schema
# preference). The table below reflects the real shape as-is; querying at
# finding-granularity requires CROSS JOIN UNNEST(findings) — see
# ITDR_WAVE_BUILD_LOG.md for the real correlation query and its output.
#
# Only the stable, homogeneous top-level per-finding fields are typed here
# (PolicyName/PolicyArn/RiskScore/Severity/FindingType/ai_summary/ai_attack).
# The nested Findings (rule-level list), Document, and Remediation fields
# are genuinely heterogeneous across FindingType ('policy' Documents are
# AWS policy JSON, 'azure_rbac' Documents are ARM role definitions/
# assignments, 'credential' Documents are always {}) — left unmapped
# rather than forcing one rigid struct shape across all three. The openx
# JsonSerDe ignores JSON keys with no matching column; it doesn't error.
resource "aws_glue_catalog_table" "iam_auditor_findings" {
  name          = "iam_auditor_findings"
  database_name = "okta_siem_db" # literal name, same as mcig_governance_findings above — Glue Data Catalog is account/region-global, no data source needed
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    "classification"            = "json"
    "projection.enabled"        = "true"
    "projection.year.type"      = "integer"
    "projection.year.range"     = "2024,2030"
    "projection.month.type"     = "integer"
    "projection.month.range"    = "1,12"
    "projection.month.digits"   = "2"
    "projection.day.type"       = "integer"
    "projection.day.range"      = "1,31"
    "projection.day.digits"     = "2"
    "storage.location.template" = "s3://${data.aws_s3_bucket.org_siem_logs.bucket}/source=iam-auditor/year=$${year}/month=$${month}/day=$${day}/"
  }

  storage_descriptor {
    location      = "s3://${data.aws_s3_bucket.org_siem_logs.bucket}/source=iam-auditor/"
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat"

    ser_de_info {
      serialization_library = "org.openx.data.jsonserde.JsonSerDe"
    }

    columns {
      name = "job_id"
      type = "string"
    }
    columns {
      name = "scan_time"
      type = "string"
    }
    columns {
      name = "source"
      type = "string"
    }
    columns {
      # One S3 object = one scan run = one array of findings, not one row
      # per finding. See the file header comment above for why.
      name = "findings"
      type = "array<struct<policyname:string,policyarn:string,riskscore:int,severity:string,findingtype:string,ai_summary:string,ai_attack:string>>"
    }
  }

  partition_keys {
    name = "year"
    type = "int"
  }
  partition_keys {
    name = "month"
    type = "int"
  }
  partition_keys {
    name = "day"
    type = "int"
  }
}
