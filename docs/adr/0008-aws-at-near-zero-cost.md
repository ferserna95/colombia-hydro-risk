# 0008. AWS for ingestion and the raw archive, at near-zero cost

- Status: Accepted (amends [0001](0001-zero-cost-stack.md); amended by [0011](0011-daily-extraction-in-databricks-job.md))
- Date: 2026-12-17

## Context
ADR 0001 kept AWS out to guarantee $0. But AWS is the most requested cloud in data engineering roles, and the
project's ingestion side (small scheduled HTTP extractions, a raw archive) fits services whose always-free
allowances are far above what it needs. The risk to control is not the steady state but mistakes: an
always-on resource, a forgotten test stack, leaked keys.

## Decision
Use AWS for what it does cheaply and well; keep Databricks Free Edition for processing and analytics.

| Piece | AWS service | Expected use | Cost |
|-------|-------------|--------------|------|
| Daily extraction | Lambda (Python, standard-library extractors) | ~20 calls/day, ~2,000 GB-s/month | always-free tier (1M requests, 400,000 GB-s) |
| Schedule | EventBridge Scheduler | 30 invocations/month | always-free tier (14M) |
| Raw archive (system of record) | S3 Standard | ~0.5 GB, ~600 PUTs/month | ~$0.02/month |
| Ad hoc SQL on raw | Athena + Glue Data Catalog | a few queries on 0.5 GB | < $0.01/month |
| Databricks token | SSM Parameter Store (standard) | 1 parameter | free |
| Logs | CloudWatch Logs, 14-day retention | a few MB | free tier (5 GB) |
| CI access | IAM role assumed by GitHub Actions via OIDC | no access keys | free |
| Guardrail | AWS Budgets: alerts at $0.50 and $1 | | free |

Flow: EventBridge Scheduler -> Lambda runs `hydro_ingest` -> writes the month file to S3 and to the Unity
Catalog volume -> Databricks Auto Loader reads the volume. S3 holds the long-term copy, independent of the
Databricks workspace.

Rules:
- Everything lives in `infra/aws` as Terraform, tagged `project=colombia-hydro-risk`; `terraform destroy`
  removes it all. No console-made resources.
- No always-on or provisioned services (NAT gateway, EC2, RDS, Redshift, MSK, OpenSearch, Glue jobs, Kinesis).
- The owner approves every `terraform apply`. The account plan is the owner's decision; nothing here upgrades it.
- On the AWS Free plan, the account closes after six months or when its credits run out unless the owner
  upgrades. Raw data is also kept on Databricks and locally, so a closed account loses nothing.

## Consequences
- The project shows AWS and Databricks working together: serverless ingestion, S3 as a data lake, IAM with
  OIDC, infrastructure as code, cost controls.
- Expected bill: $0 while on credits, about $0.02/month afterwards; a $1 budget alert catches mistakes early.
- Lambda's 15-minute limit fits daily runs, not full backfills; backfills keep running from a laptop or Actions.
- One more cloud to secure; mitigated by OIDC, least-privilege roles and no long-lived keys.
