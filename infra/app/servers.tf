# ==============================
# App servers: an Auto Scaling Group of EC2 instances
# ==============================
#
# The group always keeps at least 2 servers, one in each availability
# zone. If a server stops answering /health, the group terminates it
# and starts a fresh one, with no one stepping in.

# Latest Amazon Linux 2023 image, published by AWS
data "aws_ssm_parameter" "amazon_linux" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

# Blueprint for every server the group starts
resource "aws_launch_template" "app" {
  name_prefix   = "${var.project}-app-"
  image_id      = data.aws_ssm_parameter.amazon_linux.insecure_value
  instance_type = var.instance_type

  iam_instance_profile {
    name = aws_iam_instance_profile.app.name
  }

  vpc_security_group_ids = [local.foundation.app_security_group_id]

  # Startup script: installs the app and starts it (see user_data.sh)
  user_data = base64encode(templatefile("${path.module}/user_data.sh", {
    repo_url      = var.repo_url
    repo_branch   = var.repo_branch
    region        = var.region
    db_param_name = local.foundation.database_url_parameter_name
    app_log_group = aws_cloudwatch_log_group.app.name
    setup_log     = aws_cloudwatch_log_group.setup.name
  }))

  # Encrypted disk
  block_device_mappings {
    device_name = "/dev/xvda"

    ebs {
      volume_size           = 10
      volume_type           = "gp3"
      encrypted             = true
      delete_on_termination = true
    }
  }

  # IMDSv2 only: protects the server's temporary credentials from
  # being stolen through request-forgery bugs
  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }

  # CPU metrics every minute instead of every 5 (clearer in the demo)
  monitoring {
    enabled = true
  }

  tag_specifications {
    resource_type = "instance"
    tags          = { Name = "${var.project}-app" }
  }

  update_default_version = true
}

resource "aws_autoscaling_group" "app" {
  name = "${var.project}-app"

  min_size         = 2
  max_size         = 4
  desired_capacity = 2

  # Spread over both public subnets = both availability zones
  vpc_zone_identifier = local.foundation.public_subnet_ids
  target_group_arns   = [aws_lb_target_group.app.arn]

  # Replace servers the load balancer marks unhealthy, not only ones
  # whose hardware failed. 5 minutes for a new server to install first.
  health_check_type         = "ELB"
  health_check_grace_period = 300

  launch_template {
    id      = aws_launch_template.app.id
    version = aws_launch_template.app.latest_version
  }

  # When the launch template changes (new code version, new settings),
  # replace servers one at a time, keeping the site up
  instance_refresh {
    strategy = "Rolling"
    preferences {
      min_healthy_percentage = 50
    }
  }

  # Group size metrics for the dashboard (free)
  enabled_metrics = ["GroupInServiceInstances", "GroupDesiredCapacity"]

  tag {
    key                 = "Name"
    value               = "${var.project}-app"
    propagate_at_launch = true
  }

  # Scaling (below) changes the size; don't reset it on every apply
  lifecycle {
    ignore_changes = [desired_capacity]
  }
}

# Performance: add servers (up to 4) when average CPU goes above 60%,
# remove them when load drops (never below 2)
resource "aws_autoscaling_policy" "cpu" {
  name                   = "${var.project}-cpu-target"
  autoscaling_group_name = aws_autoscaling_group.app.name
  policy_type            = "TargetTrackingScaling"

  target_tracking_configuration {
    predefined_metric_specification {
      predefined_metric_type = "ASGAverageCPUUtilization"
    }
    target_value = 60
  }
}
