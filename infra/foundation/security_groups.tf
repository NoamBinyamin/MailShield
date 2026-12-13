# ==============================
# Security groups: a firewall around each tier
# ==============================
#
#   internet --80--> ALB --8000--> servers --5432--> database
#
# Each tier only accepts traffic from the tier before it. Nothing from
# the internet can reach the servers or the database directly.

resource "aws_security_group" "alb" {
  name        = "${var.project}-alb"
  description = "Load balancer: HTTP from the internet"
  vpc_id      = aws_vpc.main.id

  ingress {
    description = "HTTP from anywhere"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    description = "To the servers"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = [aws_vpc.main.cidr_block]
  }

  tags = { Name = "${var.project}-alb" }
}

resource "aws_security_group" "app" {
  name        = "${var.project}-app"
  description = "App servers: only from the load balancer"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "App port, from the load balancer only"
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }

  # Outbound: download code and packages, send logs and metrics to
  # CloudWatch, reach the database. No SSH port is open: administrators
  # connect through SSM Session Manager instead.
  egress {
    description = "All outbound"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${var.project}-app" }
}

resource "aws_security_group" "db" {
  name        = "${var.project}-db"
  description = "Database: only from the app servers"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "PostgreSQL, from the app servers only"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id]
  }

  # No egress rule: the database never starts connections

  tags = { Name = "${var.project}-db" }
}
