variable "region" {
  type    = string
  default = "eu-north-1"
}

variable "github_repo" {
  description = "owner/name of the only repository allowed to deploy (case-sensitive)"
  type        = string
  default     = "Sanjai1232005/Incidentlens"
}

variable "budget_email" {
  description = "Where to send the cost alert. Empty: no budget. Needs AWS Budgets permissions."
  type        = string
  default     = ""
}

variable "budget_usd" {
  type    = number
  default = 5
}
