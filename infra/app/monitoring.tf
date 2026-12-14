# ==============================
# Logs
# ==============================

# Application logs
resource "aws_cloudwatch_log_group" "app" {
  name              = "/${var.project}/app"
  retention_in_days = 7
}

# Server initialization logs
resource "aws_cloudwatch_log_group" "setup" {
  name              = "/${var.project}/setup"
  retention_in_days = 7
}

# ==============================
# Email notifications
# ==============================

# Central notification channel
resource "aws_sns_topic" "alerts" {
  name = "${var.project}-alerts"
}

# Send notifications by email
resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# ==============================
# Alarms
# ==============================

# Identify our load balancer and target group
locals {
  alb_dimensions = {
    LoadBalancer = aws_lb.app.arn_suffix
    TargetGroup  = aws_lb_target_group.app.arn_suffix
  }
}

# Detect loss of server redundancy
resource "aws_cloudwatch_metric_alarm" "unhealthy_hosts" {
  alarm_name          = "${var.project}-unhealthy-hosts"
  alarm_description   = "Fewer than two healthy servers"
  namespace           = "AWS/ApplicationELB"
  metric_name         = "HealthyHostCount"
  dimensions          = local.alb_dimensions
  statistic           = "Minimum"
  period              = 60
  evaluation_periods  = 2
  comparison_operator = "LessThanThreshold"
  threshold           = 2
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# Detect application failures
resource "aws_cloudwatch_metric_alarm" "server_errors" {
  alarm_name          = "${var.project}-5xx-errors"
  alarm_description   = "Five or more server errors in five minutes"
  namespace           = "AWS/ApplicationELB"
  metric_name         = "HTTPCode_Target_5XX_Count"
  dimensions          = local.alb_dimensions
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 5
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# ==============================
# Dashboard
# ==============================

resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = var.project

  dashboard_body = jsonencode({
    widgets = [
      # Server availability
      {
        type = "metric"
        x    = 0, y = 0, width = 12, height = 6

        properties = {
          title  = "Healthy Servers"
          region = var.region
          period = 60
          stat   = "Minimum"

          metrics = [
            ["AWS/ApplicationELB", "HealthyHostCount",
              "LoadBalancer", aws_lb.app.arn_suffix,
            "TargetGroup", aws_lb_target_group.app.arn_suffix]
          ]
        }
      },

      # Incoming traffic
      {
        type = "metric"
        x    = 12, y = 0, width = 12, height = 6

        properties = {
          title  = "Request Count"
          region = var.region
          period = 60
          stat   = "Sum"

          metrics = [
            ["AWS/ApplicationELB", "RequestCount",
            "LoadBalancer", aws_lb.app.arn_suffix]
          ]
        }
      },

      # CPU per server (basic EC2 monitoring)
      {
        type = "metric"
        x    = 0, y = 6, width = 12, height = 6

        properties = {
          title  = "CPU Utilization"
          region = var.region
          period = 300

          metrics = [[{
            expression = "SEARCH('{AWS/EC2,InstanceId} MetricName=\"CPUUtilization\"', 'Average', 300)"
          }]]
        }
      },

      # Memory per server (requires CloudWatch Agent)
      {
        type = "metric"
        x    = 12, y = 6, width = 12, height = 6

        properties = {
          title  = "Memory Utilization"
          region = var.region
          period = 60

          metrics = [[{
            expression = "SEARCH('{CWAgent,AutoScalingGroupName,InstanceId} MetricName=\"mem_used_percent\"', 'Average', 60)"
          }]]
        }
      },

      # Successful and failed requests
      {
        type = "metric"
        x    = 0, y = 12, width = 24, height = 6

        properties = {
          title  = "HTTP Responses"
          region = var.region
          period = 60
          stat   = "Sum"

          metrics = [
            ["AWS/ApplicationELB", "HTTPCode_Target_2XX_Count",
            "LoadBalancer", aws_lb.app.arn_suffix],
            ["AWS/ApplicationELB", "HTTPCode_Target_3XX_Count",
            "LoadBalancer", aws_lb.app.arn_suffix],
            ["AWS/ApplicationELB", "HTTPCode_Target_4XX_Count",
            "LoadBalancer", aws_lb.app.arn_suffix],
            ["AWS/ApplicationELB", "HTTPCode_Target_5XX_Count",
            "LoadBalancer", aws_lb.app.arn_suffix],
            ["AWS/ApplicationELB", "HTTPCode_ELB_5XX_Count",
            "LoadBalancer", aws_lb.app.arn_suffix]
          ]
        }
      },

      # Current alarm states
      {
        type = "alarm"
        x    = 0, y = 18, width = 24, height = 2

        properties = {
          title = "Alarms"
          alarms = [
            aws_cloudwatch_metric_alarm.unhealthy_hosts.arn,
            aws_cloudwatch_metric_alarm.server_errors.arn
          ]
        }
      }
    ]
  })
}
