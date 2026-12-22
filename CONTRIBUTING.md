# Contributing and project rules

These rules keep the project free to run, reproducible and honest about its data. The reasons are in
[docs/adr](docs/adr/README.md).

## Cost rules
- **Databricks: Free Edition only.** Serverless compute, one SQL warehouse (2X-Small), at most 5 concurrent job
  tasks, one pipeline per type, a daily fair-use quota (exceeding it stops compute for the day, no data loss),
  outbound internet only to trusted domains, no commercial use. Jobs must be incremental: daily windows, not
  full reloads.
- **AWS: always-free or within a $1/month budget** ([ADR 0008](docs/adr/0008-aws-at-near-zero-cost.md)).
  - Every resource is defined in `infra/aws` (Terraform), tagged `project=colombia-hydro-risk`, and removable
    with `terraform destroy`. Nothing is created by hand in the console.
  - The owner approves each `terraform apply`. The account stays on the plan the owner chose; nothing in this
    repository upgrades it.
  - No always-on services: no NAT gateways, no EC2, RDS, Redshift, MSK or OpenSearch, no provisioned capacity.
  - Use OIDC roles for GitHub Actions; never long-lived access keys.
- **GitHub Actions**: public repository minutes are free; keep scheduled jobs short.

## Authorship
- Every commit has a single author: the repository owner. No co-author trailers and no bot commits;
  dependency updates proposed by Dependabot are applied by the owner in their own commit.
- The `commit-msg` hook enforces this. Run `pre-commit install` once after cloning.

## Development
```bash
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pre-commit install
pytest -q                                          # Spark tests need Java 17 (JAVA_HOME)
pre-commit run --all-files                         # ruff, mypy, secret and authorship checks
```
On Windows, a host name with an underscore breaks Spark; the test fixture already binds the driver to
127.0.0.1.

## Data conventions
- Extractors in `src/hydro_ingest` use the standard library only, so they run unchanged in GitHub Actions,
  AWS Lambda or a laptop.
- Raw files are envelopes (untouched response plus request and `extracted_at`), one file per calendar month:
  `xm/{metric}/{entity}/{YYYY}/{YYYY-MM}.json`, `simem/{dataset}/{YYYY}/{YYYY-MM}.json`,
  `ideam/{dataset}/{YYYY}/{MM}/{YYYY-MM-DD}.csv.gz`. Reruns overwrite the same key.
- Raw data never enters git (`data/` is ignored).
- A new source or field needs a contract in `config/contracts.toml`. Calibrate it with
  `python -m hydro_quality.contracts ./data/raw --all` and record surprising findings in an ADR.
- After a backfill: `python scripts/check_backfill.py ./data/raw` must print `OK: nothing missing`.

## Databricks
- Deploy only through the bundle (`databricks.yml`, `resources/`). Merging to `main` deploys it: the
  `Deploy Databricks` workflow runs after CI passes ([ADR 0016](docs/adr/0016-continuous-deployment.md)). A manual
  `databricks bundle deploy` uses the same identity and state, for urgent fixes only. Nothing is created by hand
  in the console, and edits made in the dashboard UI are overwritten only on purpose (`--force`).
- CI secrets: `DATABRICKS_TOKEN` (the owner's personal access token, 90 days) and the repository variable
  `AWS_DEPLOY_ROLE_ARN`. Without them, validation and deploys are skipped instead of failing.
- The public dashboard ([ADR 0019](docs/adr/0019-public-dashboard-on-github-pages.md)) is published by the
  `Publish site` workflow. To preview it, run `python -m hydro_site.export site/data.json` with `DATABRICKS_HOST`,
  `DATABRICKS_TOKEN` and `DATABRICKS_WAREHOUSE_ID` set, then `python -m http.server -d site`. `data.json` never enters git.
- Pipeline code must not read data at definition time (no `collect()` outside a flow): Bronze can be empty when
  the pipeline is analyzed.

## Decisions
A change in architecture, cost or data source gets an ADR in `docs/adr/` before the code. Accepted ADRs are
not rewritten; a new ADR amends or supersedes them.

## Publishing
Pushing, opening pull requests and publishing results are done by the owner. Run `pre-commit run --all-files`
and `pytest -q` before every push.
