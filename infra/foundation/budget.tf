# ==============================
# Budget alerts
# ==============================
#
# The account runs on $100 of credits. Emails a warning before spend
# gets close to the limit, so nothing is ever left running by surprise.

data "aws_caller_identity" "current" {}

resource "aws_budgets_budget" "monthly" {
  name         = "${var.project}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  # Count real usage, before credits are applied
  cost_types {
    include_credit = false
  }

  # Alert when actual spend reaches 50% and 80% of the budget
  dynamic "notification" {
    for_each = [50, 80]

    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.alert_email]
    }
  }

  # And when AWS forecasts the month will go over the budget
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.alert_email]
  }
}
