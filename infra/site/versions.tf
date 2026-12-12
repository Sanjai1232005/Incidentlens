terraform {
  required_version = ">= 1.9"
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
  # State is a local file (gitignored): one developer, and no bucket needed to bootstrap it.
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "incidentlens", managed_by = "terraform" }
  }
}
