# 0016. Continuous deployment from main

- Status: Accepted
- Date: 2026-12-21

## Context
Everything runs on a schedule, but every change still reaches Databricks and AWS by hand: `databricks bundle
deploy` and Lambda updates from the owner's machine. What runs can drift from what is on `main`, and nothing
checks the bundle until someone deploys it. The `Deploy extractor` workflow exists but has never been switched
on, and it would have failed: `aws lambda wait function-updated` calls `GetFunctionConfiguration`, which the
deploy role does not grant.

## Decision
- **Validate in CI.** A `bundle` job runs `databricks bundle validate` on every push and same-repository pull
  request. It is skipped when the `DATABRICKS_TOKEN` secret is absent (forks get no secrets).
- **Deploy after CI passes on main.** `Deploy Databricks` runs `bundle deploy` when the CI workflow succeeds on
  `main`, or on manual dispatch. One deployment at a time; it never runs the job (the 07:00 schedule does) and
  never passes `--force`: if someone edited the dashboard in the UI, the deploy fails instead of overwriting it.
- **Same identity as manual deploys.** The token is the owner's personal access token, so CI and a laptop
  share one bundle root and one deployment state, and nothing is created twice. Free Edition is a single-user
  workspace; a service principal would get its own root and duplicate every resource.
- **Lambda code through OIDC.** `Deploy extractor` keeps its role (`sub` = `main` only, no stored keys) and
  waits with `function-updated-v2`, which uses `GetFunction`, a permission the role already has. No
  `--publish`: the function has no aliases, so versions would only pile up.
- **Infrastructure stays manual.** `terraform apply` is still run by the owner after reading the plan; CI only
  checks `fmt` and `validate`.

## Consequences
- A merge to `main` is a release: Databricks within minutes, the Lambda for its next 06:00 run.
- The token is a secret to rotate: 90-day lifetime, stored only in GitHub. If it expires, validation and
  deploys fail loudly; the schedule keeps running the last deployed version.
- A later `terraform apply` may re-upload the same extractor code (the zip is rebuilt locally); harmless.
- Cost stays at $0: public repository minutes are free.
