# ==============================
# Logs
# ==============================

# The app's JSON logs (one stream per server)
resource "aws_cloudwatch_log_group" "app" {
  name              = "/${var.project}/app"
  retention_in_days = 7
}

# Server setup output (user_data), for troubleshooting a server that
# never became healthy
resource "aws_cloudwatch_log_group" "setup" {
  name              = "/${var.project}/setup"
  retention_in_days = 7
}

# Count failed requests from the app's own logs, split by who caused
# them: the client (bad input, 4xx) or the app (real failures, 5xx)
resource "aws_cloudwatch_log_metric_filter" "errors" {
  for_each = {
    ClientErrors = "client"
    ServerErrors = "server"
  }

  name           = "${var.project}-${lower(each.key)}"
  log_group_name = aws_cloudwatch_log_group.app.name
  pattern        = "{ $.event = \"request_completed\" && $.error_category = \"${each.value}\" }"

  metric_transformation {
    name          = each.key
    namespace     = "MailShield"
    value         = "1"
    default_value = "0"
  }
}


# ==============================
# Alarms, emailed through SNS
# ==============================

resource "aws_sns_topic" "alerts" {
  name = "${var.project}-alerts"
}

# AWS emails a confirmation link once; alarms arrive after it's clicked
resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

locals {
  alb_dimensions = {
    LoadBalancer = aws_lb.app.arn_suffix
    TargetGroup  = aws_lb_target_group.app.arn_suffix
  }
}

# A server stopped answering /health
resource "aws_cloudwatch_metric_alarm" "unhealthy_hosts" {
  alarm_name          = "${var.project}-unhealthy-hosts"
  alarm_description   = "A server is failing the load balancer health check"
  namespace           = "AWS/ApplicationELB"
  metric_name         = "UnHealthyHostCount"
  dimensions          = local.alb_dimensions
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 2
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# The app is returning server errors (5xx)
resource "aws_cloudwatch_metric_alarm" "server_errors" {
  alarm_name          = "${var.project}-5xx-errors"
  alarm_description   = "The app returned 5 or more server errors in 5 minutes"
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

# Servers are overloaded
resource "aws_cloudwatch_metric_alarm" "high_cpu" {
  alarm_name          = "${var.project}-high-cpu"
  alarm_description   = "Average server CPU above 80% for 3 minutes"
  namespace           = "AWS/EC2"
  metric_name         = "CPUUtilization"
  dimensions          = { AutoScalingGroupName = aws_autoscaling_group.app.name }
  statistic           = "Average"
  period              = 60
  evaluation_periods  = 3
  comparison_operator = "GreaterThanThreshold"
  threshold           = 80
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}


# ==============================
# Dashboard: one screen for the whole environment
# ==============================

locals {
  lb  = aws_lb.app.arn_suffix
  tg  = aws_lb_target_group.app.arn_suffix
  asg = aws_autoscaling_group.app.name
  db  = local.foundation.db_instance_identifier

  # Shared settings for every graph
  graph = {
    view    = "timeSeries"
    region  = var.region
    period  = 60
    stacked = false
  }
}

resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = var.project

  dashboard_body = jsonencode({
    widgets = [

      # Row 1: health and traffic
      {
        type = "metric", x = 0, y = 0, width = 8, height = 6
        properties = merge(local.graph, {
          title = "1. Are the servers healthy? (load balancer health check)"
          stat  = "Maximum"
          metrics = [
            ["AWS/ApplicationELB", "HealthyHostCount", "TargetGroup", local.tg, "LoadBalancer", local.lb, { label = "Healthy", color = "#2ca02c" }],
            [".", "UnHealthyHostCount", ".", ".", ".", ".", { label = "Unhealthy", color = "#d62728" }]
          ]
          yAxis = { left = { min = 0 } }
        })
      },
      {
        type = "metric", x = 8, y = 0, width = 8, height = 6
        properties = merge(local.graph, {
          title   = "3. Requests reaching the load balancer (per minute)"
          stat    = "Sum"
          metrics = [["AWS/ApplicationELB", "RequestCount", "LoadBalancer", local.lb, { label = "Requests" }]]
          yAxis   = { left = { min = 0 } }
        })
      },
      {
        type = "metric", x = 16, y = 0, width = 8, height = 6
        properties = merge(local.graph, {
          title = "4. Succeeding or failing? (responses by status)"
          stat  = "Sum"
          metrics = [
            ["AWS/ApplicationELB", "HTTPCode_Target_2XX_Count", "LoadBalancer", local.lb, { label = "2xx success", color = "#2ca02c" }],
            [".", "HTTPCode_Target_3XX_Count", ".", ".", { label = "3xx redirect (after a scan)", color = "#1f77b4" }],
            [".", "HTTPCode_Target_4XX_Count", ".", ".", { label = "4xx client error", color = "#ff7f0e" }],
            [".", "HTTPCode_Target_5XX_Count", ".", ".", { label = "5xx app error", color = "#d62728" }],
            [".", "HTTPCode_ELB_5XX_Count", ".", ".", { label = "5xx from load balancer (no healthy server)", color = "#9467bd" }]
          ]
          yAxis = { left = { min = 0 } }
        })
      },

      # Row 2: resources and speed
      {
        type = "metric", x = 0, y = 6, width = 8, height = 6
        properties = merge(local.graph, {
          title   = "2. CPU per server (%)"
          metrics = [[{ expression = "SEARCH('{AWS/EC2,InstanceId} MetricName=\"CPUUtilization\"', 'Average', 60)", id = "cpu", label = "" }]]
          yAxis   = { left = { min = 0, max = 100 } }
        })
      },
      {
        type = "metric", x = 8, y = 6, width = 8, height = 6
        properties = merge(local.graph, {
          title   = "2. Memory used per server (%)"
          metrics = [[{ expression = "SEARCH('{CWAgent,AutoScalingGroupName,InstanceId} MetricName=\"mem_used_percent\"', 'Average', 60)", id = "mem", label = "" }]]
          yAxis   = { left = { min = 0, max = 100 } }
        })
      },
      {
        type = "metric", x = 16, y = 6, width = 8, height = 6
        properties = merge(local.graph, {
          title = "Response time (seconds)"
          metrics = [
            ["AWS/ApplicationELB", "TargetResponseTime", "LoadBalancer", local.lb, { stat = "Average", label = "Average" }],
            ["...", { stat = "p95", label = "p95 (slowest 5%)" }]
          ]
          yAxis = { left = { min = 0 } }
        })
      },

      # Row 3: app errors from the logs, database, scaling
      {
        type = "metric", x = 0, y = 12, width = 8, height = 6
        properties = merge(local.graph, {
          title = "4. Failed requests by cause (from the app logs)"
          stat  = "Sum"
          metrics = [
            ["MailShield", "ClientErrors", { label = "Client: invalid input (4xx)", color = "#ff7f0e" }],
            [".", "ServerErrors", { label = "Server: app failure (5xx)", color = "#d62728" }]
          ]
          yAxis = { left = { min = 0 } }
        })
      },
      {
        type = "metric", x = 8, y = 12, width = 8, height = 6
        properties = merge(local.graph, {
          title = "Database (RDS)"
          stat  = "Average"
          metrics = [
            ["AWS/RDS", "CPUUtilization", "DBInstanceIdentifier", local.db, { label = "CPU %" }],
            [".", "DatabaseConnections", ".", ".", { label = "Connections", yAxis = "right" }]
          ]
          yAxis = { left = { min = 0 }, right = { min = 0 } }
        })
      },
      {
        type = "metric", x = 16, y = 12, width = 8, height = 6
        properties = merge(local.graph, {
          title = "Servers running (Auto Scaling)"
          stat  = "Maximum"
          metrics = [
            ["AWS/AutoScaling", "GroupInServiceInstances", "AutoScalingGroupName", local.asg, { label = "In service" }],
            [".", "GroupDesiredCapacity", ".", ".", { label = "Desired" }]
          ]
          yAxis = { left = { min = 0 } }
        })
      },

      # Row 4: alarms and logs
      {
        type = "alarm", x = 0, y = 18, width = 24, height = 2
        properties = {
          title = "Alarms"
          alarms = [
            aws_cloudwatch_metric_alarm.unhealthy_hosts.arn,
            aws_cloudwatch_metric_alarm.server_errors.arn,
            aws_cloudwatch_metric_alarm.high_cpu.arn
          ]
        }
      },
      {
        type = "log", x = 0, y = 20, width = 24, height = 8
        properties = {
          title  = "5. Application logs: latest warnings and errors (all servers)"
          region = var.region
          view   = "table"
          query  = <<-QUERY
            SOURCE '${aws_cloudwatch_log_group.app.name}'
            | fields @timestamp, level, event, status_code, error_category, error_message, endpoint, @logStream as server, request_id
            | filter level = "ERROR" or level = "WARNING"
            | sort @timestamp desc
            | limit 50
          QUERY
        }
      }
    ]
  })
}
