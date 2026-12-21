# 0018. Data quality you can see

- Status: Accepted
- Date: 2026-12-21

## Context
Quality is enforced in three places: data contracts on raw files, Lakeflow expectations in Silver (rows that
cannot be read are dropped, implausible ones are kept and flagged) and dbt tests in Gold. The results stay in
logs: the expectation counts live in the pipeline event log, and a source that slowly falls behind is noticed
only when the Gold freshness test fails the job. On 2026-12-21 the first automatic run showed why that matters:
XM had published the newest day in pieces, and only a regression test stopped a false value.

## Decision
- **Expectations as a table.** dbt reads the pipeline event log (`event_log(<pipeline id>)`, the id passed by
  the job as a dbt variable) into `gold.fct_pipeline_expectations`: one row per pipeline update, Silver table
  and expectation, with rows checked and rows failing. It is incremental, so history outlives the event log.
- **Rules next to the code.** The seed `expectation_rules` lists each expectation, its table, its action (drop or
  warn) and its SQL. A unit test checks it against the Python definitions, so they cannot drift.
- **Freshness per source.** `gold.fct_source_freshness`: newest day per source (XM, SIMEM spot price,
  reservoirs and scarcity price, NOAA ONI) against an allowed delay sized to how each source publishes. A dbt
  test warns on a stale source without stopping the job; the existing test on national data still fails it.
- **An alert, not a log line.** A Databricks SQL alert, declared in the bundle, checks every morning after the
  job and emails the owner when a source is stale or an expectation failed in the last day.
- **A dashboard page**, "Data quality", with freshness, the latest checks and their history.

## Consequences
- Data problems reach the owner by email the morning they happen, and the dashboard shows how the data has
  behaved over time, not only that today's run passed.
- Rows checked means rows processed in that update: all rows for materialized views, new rows for the
  streaming XM table.
- Allowed delays are judgement calls from observed publication (XM 2 days, SIMEM 2 to 3, scarcity price
  monthly, ONI about 80 days); they live in one model.
- No extra compute beyond a few SQL queries a day.
