variable "project" {
  description = "Name used in resource names and tags"
  type        = string
  default     = "mailshield"
}

variable "region" {
  description = "Must match the foundation layer"
  type        = string
  default     = "eu-north-1"
}

variable "instance_type" {
  description = "EC2 size for the app servers"
  type        = string
  default     = "t3.micro"
}

variable "alert_email" {
  description = "Email that receives CloudWatch alarms (confirm the subscription email once)"
  type        = string
}
