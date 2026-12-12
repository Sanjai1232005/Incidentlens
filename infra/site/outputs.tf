output "url" {
  value = (
    var.use_cloudfront
    ? "https://${one(aws_cloudfront_distribution.site[*].domain_name)}"
    : "https://${aws_s3_bucket.site.bucket_regional_domain_name}/index.html"
  )
}

output "bucket" {
  value = aws_s3_bucket.site.bucket
}

output "distribution" {
  description = "Empty while the site is served from S3 directly"
  value       = var.use_cloudfront ? one(aws_cloudfront_distribution.site[*].id) : ""
}

output "deploy_role" {
  value = aws_iam_role.deploy.arn
}
