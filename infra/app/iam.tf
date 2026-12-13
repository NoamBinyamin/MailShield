# ==============================
# IAM role for the app servers: only what they need
# ==============================
#
# The servers get temporary credentials from this role automatically.
# No access keys are stored on them.

# Who may use the role: EC2 instances
resource "aws_iam_role" "app" {
  name = "${var.project}-app"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

# 1. SSM Session Manager: open a shell on a server from the AWS console,
#    with no SSH port open and no SSH keys
resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.app.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

# 2. CloudWatch agent: send logs and memory/disk metrics
resource "aws_iam_role_policy_attachment" "cloudwatch" {
  role       = aws_iam_role.app.name
  policy_arn = "arn:aws:iam::aws:policy/CloudWatchAgentServerPolicy"
}

# 3. Read the database connection URL, and nothing else in Parameter Store
resource "aws_iam_role_policy" "read_database_url" {
  name = "read-database-url"
  role = aws_iam_role.app.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "ssm:GetParameter"
      Resource = local.foundation.database_url_parameter_arn
    }]
  })
}

# Wrapper that attaches the role to an EC2 instance
resource "aws_iam_instance_profile" "app" {
  name = "${var.project}-app"
  role = aws_iam_role.app.name
}
