# 0001. Zero-cost stack: Databricks Free Edition and GitHub Actions

- Status: Accepted, amended by [0008](0008-aws-at-near-zero-cost.md)
- Date: 2026-12-11

## Context
This is a public portfolio project. It must run for months without a bill, and it must show the tools data
teams hire for today: Databricks, Delta Lake, Unity Catalog, Lakeflow, dbt, CI/CD.

Databricks Free Edition gives serverless compute, Unity Catalog, Lakeflow Declarative Pipelines, a 2X-Small SQL
warehouse, AI/BI dashboards, Genie and MLflow at no cost. Its limits: a daily fair-use quota, at most 5 concurrent
job tasks, one pipeline per type, outbound internet only to a list of trusted domains, and no commercial use.

## Decision
Run the lakehouse on Databricks Free Edition and everything else (extraction, tests, deployment) on GitHub Actions.
No AWS or other paid cloud resources. (Amended by ADR 0008: AWS within always-free limits and a $1/month budget.)

## Consequences
- Cost stays at $0, and the project is reproducible by anyone with a free account.
- Jobs must be small and incremental to stay inside the daily quota: daily windows, not full reloads.
- Free Edition cannot be used commercially; a production version would move to a paid workspace without code
  changes, because deployment goes through Asset Bundles.
