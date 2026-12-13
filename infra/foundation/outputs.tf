# Values the app layer (../app) reads from this layer's state

output "region" {
  value = var.region
}

output "vpc_id" {
  value = aws_vpc.main.id
}

output "public_subnet_ids" {
  value = aws_subnet.public[*].id
}

output "alb_security_group_id" {
  value = aws_security_group.alb.id
}

output "app_security_group_id" {
  value = aws_security_group.app.id
}

output "database_url_parameter_name" {
  value = aws_ssm_parameter.database_url.name
}

output "database_url_parameter_arn" {
  value = aws_ssm_parameter.database_url.arn
}

output "db_instance_identifier" {
  value = aws_db_instance.main.identifier
}

# Shown after apply; not secret (only reachable from inside the VPC)
output "db_endpoint" {
  value = aws_db_instance.main.endpoint
}
