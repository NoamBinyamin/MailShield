# Foundation layer: network, firewalls (security groups) and the database.
# Long-lived: created ahead of the demo, because RDS takes ~10 minutes.
# The app layer (../app) builds the servers and load balancer on top of it.

terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

provider "aws" {
  region = var.region

  # Added to every resource: shows what belongs to this project in the
  # console and in the bill
  default_tags {
    tags = {
      Project   = var.project
      ManagedBy = "terraform"
      Layer     = "foundation"
    }
  }
}
