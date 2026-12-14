output "app_url" {
  description = "Open this in a browser"
  value       = "http://${aws_lb.app.dns_name}"
}

output "dashboard_url" {
  value = "https://${var.region}.console.aws.amazon.com/cloudwatch/home?region=${var.region}#dashboards/dashboard/${aws_cloudwatch_dashboard.main.dashboard_name}"
}

# Find these under CloudWatch > Log groups
output "app_log_group" {
  value = aws_cloudwatch_log_group.app.name
}

output "setup_log_group" {
  value = aws_cloudwatch_log_group.setup.name
}

output "autoscaling_group" {
  value = aws_autoscaling_group.app.name
}
