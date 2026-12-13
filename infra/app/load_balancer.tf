# ==============================
# Application Load Balancer: the single public entry point
# ==============================

resource "aws_lb" "app" {
  name               = "${var.project}-alb"
  load_balancer_type = "application"
  internal           = false

  # One node in each public subnet (both availability zones)
  subnets         = local.foundation.public_subnet_ids
  security_groups = [local.foundation.alb_security_group_id]

  # Reject malformed HTTP headers before they reach the app
  drop_invalid_header_fields = true
}

# The servers that receive traffic. The Auto Scaling Group adds and
# removes its instances here automatically.
resource "aws_lb_target_group" "app" {
  name     = "${var.project}-app"
  port     = 8000
  protocol = "HTTP"
  vpc_id   = local.foundation.vpc_id

  # When a server leaves, let its open requests finish for 30 seconds
  deregistration_delay = 30

  # Every 15 seconds the ALB asks each server GET /health.
  # 2 failures in a row: no more traffic to it. 2 successes: back in.
  # /health (not /health/db): a database outage is not fixed by
  # replacing servers, so it must not mark them unhealthy.
  health_check {
    path                = "/health"
    matcher             = "200"
    interval            = 15
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 2
  }
}

# Port 80 on the ALB forwards every request to the target group
resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.app.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.arn
  }
}
