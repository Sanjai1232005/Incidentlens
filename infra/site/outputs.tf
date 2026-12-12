output "url" {
  value = "https://${aws_cloudfront_distribution.site.domain_name}"
}

output "bucket" {
  value = aws_s3_bucket.site.bucket
}

output "distribution" {
  value = aws_cloudfront_distribution.site.id
}

output "deploy_role" {
  value = aws_iam_role.deploy.arn
}
