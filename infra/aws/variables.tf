variable "region" {
  description = "AWS region. us-east-2 is where the Databricks Free Edition workspace runs (same-region S3 access)."
  type        = string
  default     = "us-east-2"
}

variable "project" {
  description = "Name used for tags and resource names."
  type        = string
  default     = "colombia-hydro-risk"
}

variable "github_repository" {
  description = "owner/name of the GitHub repository allowed to assume the deploy role."
  type        = string
  default     = "ferserna95/colombia-hydro-risk"
}

variable "github_oidc_subject_prefix" {
  description = <<-EOT
    OIDC subject prefix when the repository uses immutable subjects, e.g. repo:owner@123/name@456
    (gh api repos/OWNER/NAME/actions/oidc/customization/sub, field sub_claim_prefix). Empty to skip.
  EOT
  type        = string
  default     = ""
}

variable "create_github_oidc_provider" {
  description = "Create the GitHub Actions OIDC provider. Set false when the account already has one (one per URL)."
  type        = bool
  default     = true
}

variable "budget_email" {
  description = "Email that receives budget alerts. Set it in terraform.tfvars (gitignored), never in git."
  type        = string
  sensitive   = true
}

variable "monthly_budget_usd" {
  description = "Monthly budget. Alerts at 50% and 100% of actual spend, and at 100% of forecast."
  type        = number
  default     = 1
}

variable "databricks_host" {
  description = "Databricks workspace URL. Empty until the workspace exists; Lambda then writes to S3 only."
  type        = string
  default     = ""
}

variable "databricks_volume" {
  description = "Unity Catalog volume path for raw files, e.g. /Volumes/hydro/raw/landing."
  type        = string
  default     = ""
}

variable "schedules" {
  description = "Daily runs per source, as cron expressions in America/Bogota time."
  type        = map(string)
  default = {
    xm    = "cron(0 6 * * ? *)"
    simem = "cron(15 6 * * ? *)"
    noaa  = "cron(30 6 10 * ? *)" # monthly: NOAA updates ONI once a month
  }
}

variable "lookback_days" {
  description = "Days re-extracted on each run; XM and SIMEM revise recent values."
  type        = number
  default     = 10
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention for the Lambda."
  type        = number
  default     = 14
}

variable "athena_scan_limit_bytes" {
  description = "Athena cancels any query that would scan more than this (cost guardrail)."
  type        = number
  default     = 1073741824 # 1 GiB: about $0.005 per query
}
