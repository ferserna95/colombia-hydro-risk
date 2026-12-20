output "raw_bucket" {
  description = "S3 bucket holding the raw archive"
  value       = aws_s3_bucket.raw.bucket
}

output "extractor_function" {
  description = "Lambda function name, for manual test invocations"
  value       = aws_lambda_function.extractor.function_name
}

output "github_deploy_role_arn" {
  description = "Store as the AWS_DEPLOY_ROLE_ARN variable in the GitHub repository"
  value       = aws_iam_role.github_deploy.arn
}

output "databricks_token_parameter" {
  description = "SSM parameter to fill with the Databricks token (see ssm.tf)"
  value       = aws_ssm_parameter.databricks_token.name
}

output "athena_workgroup" {
  description = "Athena workgroup with the scan limit and saved queries"
  value       = aws_athena_workgroup.hydro.name
}

output "alerts_topic" {
  description = "SNS topic that emails extractor failures"
  value       = aws_sns_topic.alerts.arn
}
