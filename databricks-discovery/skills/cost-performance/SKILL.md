---
name: cost-performance
description: "Review what a Databricks workspace spends and where, from the system-table reads Velox saved in the project (billing, jobs and query history, as aggregates, at list price) — and write cost and performance findings, each with its saving, its trade-off and the saved file it rests on, plus an open question for every view that could not be read. Use when the turn says to load cost-performance, for a cost review, a FinOps review, 'why is the bill rising', 'which jobs cost the most', or the cost section of an assessment. Reads files only: never queries a workspace, never changes a setting."
compatibility: "Reads JSON files. The reads are made before the turn by Velox (the Velox Databricks App's read_system_tables, one file per view)."
metadata:
  version: "0.2.0"
  parent: discovery-intake
---

# Cost & performance — from the reads Velox saved, nothing else

A cost review on Velox reads each workspace through its own Velox app **before** you are asked:
`read_system_tables`, five views, the last 30 days, saved in the project as

```
assessment/<project>/system-tables/<date>/<env>/<view>.json
  cost_by_day · cost_by_job · cost_by_warehouse · jobs · queries_by_warehouse
assessment/<project>/system-tables/<date>/not_measured.json
  {"not_measured": [{"workspace": "PROD", "reason": "Velox not installed"}]}
```

The turn names the folder, every view or workspace that was not read and why, and the run folder to
write. **You do not query the workspace.** No SQL, no `databricks` command, no other app tool: the
files are the evidence, and the same five views every time is what makes two reviews comparable.

## What is in the files

| View | Rows | Use it for |
|---|---|---|
| `cost_by_day` | per day, product (`JOBS`, `SQL`, `ALL_PURPOSE`, `DLT`, …) and unit | the total, the trend, what kind of compute spends it |
| `cost_by_job` | per job id, most expensive first | the job cost drivers and their share of the total |
| `cost_by_warehouse` | per SQL warehouse id, most expensive first | the warehouse cost drivers |
| `jobs` | the top jobs with `name`, `runs`, `run_seconds`, `dbu`, `list_cost`, `deleted`, and `code` (notebook paths, Python files, Git source) or a `note` | what each expensive job is, how often it runs, what it runs |
| `queries_by_warehouse` | per warehouse and statement type: `statements`, `total_seconds`, `avg_seconds`, `read_bytes`, `produced_rows` — never a statement's text | the load on each warehouse, slow statement types |

Every answered file carries `since`, `until`, `price: "list"`, `currency` and `notes` (the billing
lag, SKUs with no list price). A view the app refused is `{"view": …, "refused": "<the app's words>"}`.

## Rules

Each rule names the view it reads. Write a finding only when the numbers in the files support it.
Rules 8–12 are the FinOps dashboard's own heuristics (`finops-summary.ts`, `finops-scorecard.ts` in
the desktop) with the same thresholds, so the report and the dashboard flag the same things.

1. **Top cost drivers.** The jobs and warehouses that make most of the total (`cost_by_job`,
   `cost_by_warehouse` against the sum of `cost_by_day`), each with its share. A driver is a fact,
   not a finding, unless something below explains why it costs what it does.
2. **All-purpose compute for scheduled work.** `ALL_PURPOSE` holding a large share in `cost_by_day`
   while `jobs` shows scheduled runs: jobs on interactive clusters pay the all-purpose rate. `cost`.
3. **A job that runs more than its data needs.** Many `runs` and steady `dbu` per run for a job whose
   name or code points at a full reload (`jobs`). `cost`. Trade-off: an incremental load needs a
   watermark and a backfill path.
4. **Slow statement types.** A statement type whose `avg_seconds` or `read_bytes` per statement
   stands out on its warehouse (`queries_by_warehouse`). `performance`. You cannot see which query,
   so say which warehouse and type, and ask who owns it.
5. **A rising spend.** A product whose daily cost rises across the window (`cost_by_day`). 30 days
   show a trend, not a month end: say so.
6. **What you cannot price.** A SKU in `notes` with no list price: its cost is left out of every
   total; name it.
7. **Unit costs** — facts, said in `review.md` and in the `detail` of the finding they explain:
   per warehouse, list cost ÷ `statements`, scaled **per 1,000 statements only when it ran ≥ 1,000**,
   else per statement; per job, list cost ÷ `runs`; overall, `cost_by_day` list cost ÷ DBU of its DBU
   rows (per DBU). A finding only when one unit cost changes a decision (two warehouses serving the
   same load at very different costs per statement). `cost`, `saving: null`.
8. **An always-on product.** With ≥ 7 days in `cost_by_day`: a product billed on ≥ 90% of the days
   and within ±10% of its own median day on ≥ 80% of them — something runs around the clock. `cost`.
   Trade-off: a schedule or auto-termination means it is not there off-hours.
9. **Spike days.** A day whose total is above 2× the median day (when more days are quiet than
   billed, 2× the median *billed* day). Name the day, its multiple of the median and the **driver
   product** — the one furthest above its own median day. `cost`; ask the product's owner why.
10. **An idle warehouse.** In `cost_by_warehouse` with cost but no statement in
    `queries_by_warehouse`; or above **40 DBU per statement-hour** (its DBU ÷ `total_seconds` / 3,600
    — a Large warehouse busy the whole hour): idle until auto-stop, or sized above the load. `cost`.
    Trade-off: a cold start for the first query after a stop.
11. **An expensive run.** With ≥ 3 jobs that have a cost per run (`cost_by_job` list cost, else the
    `jobs` row's, ÷ `runs`): a job
    at **≥ 3× the median** cost per run. `cost`; with no code, say what it costs, not why.
12. **A deleted job still billed.** `jobs` marks it `deleted: true` while `cost_by_job` bills it
    in the window: check nothing still triggers it. `cost`.
13. **Commitment readiness** (Databricks DBCU). Only when the daily total is steady by rule 8's test
    (billed ≥ 90% of days, ≥ 80% within ±10% of the median day, no spike day): a `cost` finding that
    the spend is a candidate for a commitment, `saving: null` — **never a saving from a price sheet**;
    the discount is the account team's to quote. Trade-off: a commitment is paid whether used or not.
    Ask the account owner what is committed today (an open question).
14. **Allocation, ownership, budgets.** The views carry no tags, no owners and no budgets, so none of
    them is a finding: write one open question each — who owns the top drivers (Allocation), which
    tags or cost centres split the spend (Allocation), what budget and alert the spend sits under
    (Budgeting) — `ask` the account admin or FinOps lead (name: ?), `default`: "Report the spend
    unallocated, with no budget".

### The FinOps Framework on every finding

Each finding (and each open question from rule 14) names where it sits in the
[FinOps Framework](https://www.finops.org/framework/): `finops_domain` ∈ `understand` (Understand
Usage & Cost) · `value` (Quantify Business Value) · `optimize` (Optimize Usage & Cost) · `manage`
(Manage the FinOps Practice); `finops_capability`, the capability's exact name; `lever` ∈ `usage` ·
`rate` · `architecture` for an `optimize` finding, `null` for every other domain.

| Rule | `finops_domain` | `finops_capability` | `lever` |
|---|---|---|---|
| 1 Top cost drivers | understand | Reporting & Analytics | null |
| 2 All-purpose for scheduled work | optimize | Architecting for Cloud | architecture |
| 3 Runs more than its data needs | optimize | Workload Optimization | usage |
| 4 Slow statement types | optimize | Workload Optimization | usage |
| 5 Rising spend | understand | Reporting & Analytics | null |
| 6 What you cannot price | understand | Data Ingestion | null |
| 7 Unit costs | value | Unit Economics | null |
| 8 Always-on product | optimize | Workload Optimization | usage |
| 9 Spike days | understand | Anomaly Management | null |
| 10 Idle warehouse | optimize | Workload Optimization | usage |
| 11 Expensive run | optimize | Workload Optimization | usage |
| 12 Deleted job still billed | optimize | Workload Optimization | usage |
| 13 Commitment readiness | optimize | Rate Optimization | rate |
| 14 Allocation / ownership / budgets (questions) | manage | Allocation · Budgeting | null |

## Every finding

`findings.jsonl` in the run folder, through `write_records.py` (discovery-intake), with the fields
every reviewed record carries (`meaning`, `impact`, `risk`, `recommendation`) and:

- `category`: `cost` or `performance`; `severity` by the share of the total it touches;
- `finops_domain`, `finops_capability`, `lever`: from the table above (`write_records.py` refuses a
  domain or lever outside the lists, and a lever on a domain other than `optimize`);
- `evidence[0]`: the saved file and line, relative to the project root —
  `assessment/<project>/system-tables/<date>/dev/jobs.json:14`, `kind: stated`. **No saved file, no
  finding.** A second file when two views agree;
- `saving`: `{"amount": 43, "currency": "USD", "per": "day", "basis": "list price"}` — only a number
  the views support, worked from them (say how in `detail`); `null` when they do not. Never a saving
  from a price sheet ("serverless saves X" needs a trial, not a list price);
- `trade_off`: what the change costs — an SLA it touches, a cold start, a backfill. Ask the owner
  when the files cannot say (an open question);
- `migration_disposition`: left to `assessment-synthesis`. A finding that changes no decision is
  marked `none` there and stays out of the report unless it is critical or high.

Amounts are at **list price, not the client's rates** — write it that way in `impact`.

## A job's code

`jobs.code` is there only where the job is shared with the app's service principal (CAN VIEW). Where
`note` says Velox may not read the job's definition, **never say what the job does**: say what it
costs and how often it runs, and raise an open question to the job's owner to share it. A `note` for
a one-time run or a deleted job is a fact, not a gap.

## What was not read

- **A view refused** (the turn: "<ENV>'s <view> could not be read: <the app's words>"): one open
  question per view, `ask` the role the words name (an account admin enables a schema, a metastore
  admin grants the app's service principal), `default`: "Leave <view> out of the review", `impact_if_wrong`
  by what the view would have shown. Copy the app's words into `why`; do not reword them.
- **A workspace not measured** (no Velox, or its app did not answer): no finding about it. Velox
  saves the list with each reason in `system-tables/<date>/not_measured.json`, and the report names
  them from it (`assessment-synthesis` §8a). Do not write a list of your own.

## Then

Write `review.md` for the run, as every run does, and build the DRAFT report (`assessment-synthesis`,
`--include-unreviewed`). Its §8a carries what was measured, where, over which dates, at list price,
the most expensive jobs and warehouses, the workspaces not measured, and your findings grouped by
`finops_domain` — every
number in it is computed from the saved files by the generator, not written by you.

## Boundaries

Files only. No query, no write, no setting changed, no job paused. The client's negotiated prices,
costs outside DBU (storage, egress, VMs) and cloud billing are out of scope: say so when the person
asks for a total platform cost. Optimizations as a migration plan are another workflow.

## References

`../discovery-intake/references/project-type-cost-performance.md` (the project type, what to
request beyond these views) · `../discovery-intake/references/run-layout.md` (finding and question
schemas) · `../assessment-synthesis/SKILL.md` (§8a).
