# Public site (S3 + CloudFront)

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
(bucket) and `SITE_DISTRIBUTION` (distribution). Until then the deploy job is skipped.
