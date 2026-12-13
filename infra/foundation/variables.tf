variable "project" {
  description = "Name used in resource names and tags"
  type        = string
  default     = "mailshield"
}

variable "region" {
  description = "AWS region. This account only allows eu-north-1 (Stockholm)."
  type        = string
  default     = "eu-north-1"
}

variable "alert_email" {
  description = "Email that receives budget alerts (set in terraform.tfvars, not committed)"
  type        = string
}

variable "monthly_budget_usd" {
  description = "Monthly spend that triggers budget alerts"
  type        = number
  default     = 30
}
