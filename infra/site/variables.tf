variable "region" {
  type    = string
  default = "eu-north-1"
}

variable "use_cloudfront" {
  description = <<-EOT
    true: private bucket behind CloudFront (preferred). false: the bucket's objects are
    publicly readable and the site is served from S3's own HTTPS address. Set to true once
    AWS has verified the account for CloudFront.
  EOT
  type        = bool
  default     = false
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
