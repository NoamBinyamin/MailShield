# ==============================
# App servers: an Auto Scaling Group of EC2 instances
# ==============================
#
# The group always keeps at least 2 servers, one in each availability
# zone. If a server stops answering /health, the group terminates it
# and starts a fresh one, with no one stepping in.


# Amazon Linux 2023 image
data "aws_ssm_parameter" "amazon_linux" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

# Configuration for every EC2 instance
resource "aws_launch_template" "app" {
  name_prefix   = "${var.project}-app-"
  image_id      = data.aws_ssm_parameter.amazon_linux.insecure_value
  instance_type = var.instance_type

  iam_instance_profile {
    name = aws_iam_instance_profile.app.name
  }

  vpc_security_group_ids = [
    local.foundation.app_security_group_id
  ]

  # Install and start the application automatically
  user_data = base64encode(templatefile("${path.module}/user_data.sh", {
    code_bucket   = aws_s3_bucket.code.id
    code_key      = aws_s3_object.app.key
    region        = var.region
    db_param_name = local.foundation.database_url_parameter_name
    app_log_group = aws_cloudwatch_log_group.app.name
    setup_log     = aws_cloudwatch_log_group.setup.name
  }))

  # Encrypted storage
  block_device_mappings {
    device_name = "/dev/xvda"

    ebs {
      volume_size           = 10
      volume_type           = "gp3"
      encrypted             = true
      delete_on_termination = true
    }
  }

  # Require IMDSv2
  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }
}

# Maintain two application servers
resource "aws_autoscaling_group" "app" {
  name = "${var.project}-app"

  min_size         = 2
  max_size         = 2
  desired_capacity = 2

  vpc_zone_identifier = local.foundation.public_subnet_ids
  target_group_arns   = [aws_lb_target_group.app.arn]

  # Replace unhealthy servers
  health_check_type         = "ELB"
  health_check_grace_period = 300

  launch_template {
    id      = aws_launch_template.app.id
    version = aws_launch_template.app.latest_version
  }

  tag {
    key                 = "Name"
    value               = "${var.project}-app"
    propagate_at_launch = true
  }

  # Servers need these at startup: permissions and the uploaded code
  depends_on = [
    aws_iam_role_policy_attachment.ssm,
    aws_iam_role_policy_attachment.cloudwatch,
    aws_iam_role_policy.read_app_code,
    aws_s3_object.app
  ]
}
