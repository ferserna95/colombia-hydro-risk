# 0007. Pre-commit guardrails enforced locally and in CI

- Status: Accepted
- Date: 2026-12-17

## Context
Small mistakes are cheap to catch before a commit and expensive after a push: a leaked token, a 50 MB data file,
a type error, unformatted code, or commit metadata that misstates authorship.

## Decision
`.pre-commit-config.yaml` runs ruff (lint and format), mypy, file hygiene checks, private-key and Databricks-token
detection, and a commit-message check that rejects co-author trailers. The same hooks run in CI with
`pre-commit/action`, so a commit made without local hooks is still checked.

## Consequences
- Every commit on `main` is linted, typed and free of known secret patterns.
- Each commit has a single author.
- Contributors run `pre-commit install` once after cloning.
