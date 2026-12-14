# Values the app layer (../app) reads from this layer's state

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

# For troubleshooting only; not secret (reachable only inside the VPC)
output "db_endpoint" {
  value = aws_db_instance.main.endpoint
}
