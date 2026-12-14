# ==============================
# IAM role for the app servers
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

# 1. AWS managed policy for Systems Manager:
#    - Session Manager: a shell on a server with no SSH port or keys
#    - Read Parameter Store: this is how the server reads the database
#      URL. It allows reading any parameter in the account, not only
#      ours: a trade-off accepted to keep the MVP simple.
resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.app.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

# 2. AWS managed policy for the CloudWatch agent: send logs and
#    memory metrics
resource "aws_iam_role_policy_attachment" "cloudwatch" {
  role       = aws_iam_role.app.name
  policy_arn = "arn:aws:iam::aws:policy/CloudWatchAgentServerPolicy"
}

# 3. Download the app code: this one file, nothing else in S3
resource "aws_iam_role_policy" "read_app_code" {
  name = "read-app-code"
  role = aws_iam_role.app.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "s3:GetObject"
      Resource = "${aws_s3_bucket.code.arn}/${aws_s3_object.app.key}"
    }]
  })
}

# Wrapper that attaches the role to an EC2 instance
resource "aws_iam_instance_profile" "app" {
  name = "${var.project}-app"
  role = aws_iam_role.app.name
}
