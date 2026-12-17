# Terraform creates the parameter with a placeholder; the owner sets the real token once:
#   aws ssm put-parameter --name /colombia-hydro-risk/databricks-token --type SecureString --overwrite --value <token>
# The token never enters Terraform state or git. Standard parameters with the AWS-managed key are free.
resource "aws_ssm_parameter" "databricks_token" {
  name        = "/${var.project}/databricks-token"
  description = "Databricks personal access token used by the extractor to write to the raw volume"
  type        = "SecureString"
  value       = "unset"

  lifecycle {
    ignore_changes = [value]
  }
}
