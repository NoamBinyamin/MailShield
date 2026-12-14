# ==============================
# Application code: a private S3 bucket
# ==============================
#
# The GitHub repository is private, so the servers cannot clone it.
# Before `terraform apply`, pack the committed app files (from the
# project root):
#
#   git archive --format=tar.gz -o infra/app/app.tar.gz HEAD -- . ":(exclude)infra"
#
# Terraform uploads the file here, and each server downloads it at
# startup using its IAM role.
#
# New S3 buckets block all public access and encrypt objects by default.

resource "aws_s3_bucket" "code" {
  # AWS adds a unique suffix: bucket names are global across all accounts
  bucket_prefix = "${var.project}-code-"
}

resource "aws_s3_object" "app" {
  bucket = aws_s3_bucket.code.id
  key    = "app.tar.gz"
  source = "${path.module}/app.tar.gz"

  # Re-upload whenever the file's contents change
  etag = filemd5("${path.module}/app.tar.gz")
}
