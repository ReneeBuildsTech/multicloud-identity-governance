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
