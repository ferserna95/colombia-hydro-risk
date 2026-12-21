# AWS infrastructure

Serverless ingestion and the raw archive, at near-zero cost ([ADR 0008](../../docs/adr/0008-aws-at-near-zero-cost.md)).

```
EventBridge Scheduler (America/Bogota)
  xm 06:00 daily · simem 06:15 daily · noaa 06:30 on the 10th
        │
        v
Lambda (Python 3.12, arm64, 256 MB) ── reads token ──> SSM Parameter Store
        │
        ├──> S3 raw archive (versioned, TLS-only, SSE-S3) ──> Glue Catalog ──> Athena (1 GiB scan limit)
        └──> Databricks Unity Catalog volume (once the token is set)

GitHub Actions ── OIDC, no keys ──> update Lambda code after CI passes
AWS Budgets ── email at 50% / 100% of $1 and at forecast > $1
```

## Expected cost
| Service | Monthly use | Cost |
|---------|-------------|------|
| Lambda | ~70 runs, ~2,000 GB-s | $0 (always-free: 1M requests, 400,000 GB-s) |
| EventBridge Scheduler | ~70 invocations | $0 (always-free: 14M) |
| S3 | ~0.5 GB, ~2,000 requests | ~$0.02 |
| Athena | a few queries, ≤ 1 GiB each | < $0.01 |
| Glue Data Catalog | 1 database, 2 tables | $0 (first million objects) |
| SSM, CloudWatch Logs, IAM, Budgets | | $0 |

Not used on purpose: NAT gateways, EC2, RDS, Redshift, Glue jobs, Kinesis, KMS customer keys, Secrets Manager.

## Deploy (owner only)
Deployed on 2026-12-20 (27 resources, us-east-2); the raw backfill (XM 2000+, SIMEM 2013+, 492 MB) was synced
to S3 the same day. The Databricks token (scopes: `files` full access, `unity-catalog` read; one year) is in
SSM, so the Lambda also feeds the volume and is the only daily ingestion (ADR 0014). Failed runs email the
owner through the `colombia-hydro-risk-alerts` SNS topic, once its confirmation link is clicked. The account already had the GitHub OIDC provider, so
`terraform.tfvars` sets `create_github_oidc_provider = false` and the deploy role reuses it.

Every apply is reviewed and approved by the owner. Nothing here changes the account's plan.

```bash
cd infra/aws
cp terraform.tfvars.example terraform.tfvars   # set budget_email
terraform init
terraform plan -out tfplan                       # review every resource
terraform apply tfplan
```

Then:
1. Optionally upload the existing backfill: `aws s3 sync ../../data/raw s3://$(terraform output -raw raw_bucket)/`
2. When the Databricks workspace exists, set `databricks_host` and `databricks_volume` in `terraform.tfvars`,
   apply again, and store the token:
   `aws ssm put-parameter --name $(terraform output -raw databricks_token_parameter) --type SecureString --overwrite --value <token>`
3. To deploy code from CI, set the repository variable `AWS_DEPLOY_ROLE_ARN` to
   `terraform output -raw github_deploy_role_arn`. The `Deploy extractor` workflow then updates the code after
   every successful CI run on `main` (ADR 0016).
   If the repository uses immutable OIDC subjects (owner and repository ids in the `sub` claim), set
   `github_oidc_subject_prefix` to the `sub_claim_prefix` from
   `gh api repos/OWNER/NAME/actions/oidc/customization/sub` and apply; the role then accepts both forms.

Test run: `aws lambda invoke --function-name colombia-hydro-risk-extractor --payload '{"source":"noaa"}' --cli-binary-format raw-in-base64-out out.json`

## Remove everything
```bash
terraform destroy   # the bucket must be emptied first: aws s3 rm s3://<bucket> --recursive (and old versions)
```
