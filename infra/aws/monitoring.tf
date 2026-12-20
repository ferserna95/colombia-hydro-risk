# A failed extraction emails the owner (ADR 0014). The Scheduler retries silently, so without this a broken
# source or an expired Databricks token would go unnoticed. Alarms and SNS email are inside the always-free tier.
resource "aws_sns_topic" "alerts" {
  name = "${var.project}-alerts"
}

# AWS sends a confirmation email; alerts arrive only after the owner clicks the link in it.
resource "aws_sns_topic_subscription" "alerts_email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.budget_email
}

resource "aws_cloudwatch_metric_alarm" "extractor_errors" {
  alarm_name          = "${var.project}-extractor-errors"
  alarm_description   = "The extractor Lambda failed. Check its logs; an expired Databricks token shows as HTTP 401/403."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.extractor.function_name }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}
