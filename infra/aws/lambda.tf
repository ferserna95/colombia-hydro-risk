# The same standard-library extractors that run locally, zipped with the XM metric catalogue.
data "archive_file" "extractor" {
  type        = "zip"
  output_path = "${path.module}/build/extractor.zip"

  dynamic "source" {
    for_each = fileset("${path.module}/../../src/hydro_ingest", "*.py")
    content {
      filename = "hydro_ingest/${source.value}"
      content  = file("${path.module}/../../src/hydro_ingest/${source.value}")
    }
  }

  source {
    filename = "config/xm_metrics.json"
    content  = file("${path.module}/../../config/xm_metrics.json")
  }
}

resource "aws_cloudwatch_log_group" "extractor" {
  name              = "/aws/lambda/${var.project}-extractor"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role" "extractor" {
  name = "${var.project}-extractor"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "extractor" {
  name = "least-privilege"
  role = aws_iam_role.extractor.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "WriteRawFiles"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:GetObject"]
        Resource = "${aws_s3_bucket.raw.arn}/*"
      },
      {
        # HeadObject returns 404 instead of 403 for missing keys only with ListBucket.
        Sid      = "ListRawBucket"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = aws_s3_bucket.raw.arn
      },
      {
        Sid      = "ReadDatabricksToken"
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = aws_ssm_parameter.databricks_token.arn
      },
      {
        Sid      = "WriteLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.extractor.arn}:*"
      },
    ]
  })
}

resource "aws_lambda_function" "extractor" {
  function_name    = "${var.project}-extractor"
  description      = "Daily extraction of XM, SIMEM and NOAA into the raw archive"
  role             = aws_iam_role.extractor.arn
  runtime          = "python3.12"
  architectures    = ["arm64"] # Graviton: about 20% cheaper per GB-second
  handler          = "hydro_ingest.aws_lambda.handler"
  filename         = data.archive_file.extractor.output_path
  source_code_hash = data.archive_file.extractor.output_base64sha256
  memory_size      = 256
  timeout          = 900

  environment {
    variables = {
      RAW_BUCKET             = aws_s3_bucket.raw.bucket
      DATABRICKS_TOKEN_PARAM = aws_ssm_parameter.databricks_token.name
      DATABRICKS_HOST        = var.databricks_host
      DATABRICKS_VOLUME      = var.databricks_volume
    }
  }

  depends_on = [aws_cloudwatch_log_group.extractor, aws_iam_role_policy.extractor]
}

# Scheduler invokes asynchronously: Lambda retries a failed run once. No dead-letter queue, to keep the bill at zero.
resource "aws_lambda_function_event_invoke_config" "extractor" {
  function_name          = aws_lambda_function.extractor.function_name
  maximum_retry_attempts = 1
}
