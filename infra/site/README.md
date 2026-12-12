# Public site (S3, optionally CloudFront)

By default the site is served from S3's own HTTPS address and the bucket's objects are publicly
readable (not listable, not writable). To put CloudFront in front and make the bucket private
again, set `use_cloudfront = true` in `terraform.tfvars` and apply. New AWS accounts must first
be verified for CloudFront by AWS Support.

```bash
cd infra/site
terraform init
terraform apply          # creates everything; prints the URL
cd ../.. && uv run python scripts/deploy_site.py    # build and upload the site
terraform -chdir=infra/site destroy                 # removes everything
```

State is the local file `terraform.tfstate` (gitignored). Keep it: without it Terraform no
longer knows what it created.

**Cost alert:** put `budget_email = "you@example.com"` in `terraform.tfvars` (gitignored). The
AWS login needs `budgets:ViewBudget` and `budgets:ModifyBudget`.

**Deploys from GitHub:** set three repository variables (Settings → Secrets and variables →
Actions → Variables) from `terraform output`: `AWS_DEPLOY_ROLE` (deploy_role), `SITE_BUCKET`
(bucket) and, with CloudFront, `SITE_DISTRIBUTION` (distribution). Until then the deploy job is skipped.
