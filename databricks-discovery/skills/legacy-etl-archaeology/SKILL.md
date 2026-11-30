---
name: legacy-etl-archaeology
description: "Recover business rules, dependencies, and inventory from legacy data code before migrating it to Databricks - DW/ETL (T-SQL, PL/SQL and Teradata procedures, views, SSIS, Informatica, DataStage, Synapse pipelines and notebooks, scheduler jobs, report logic), application code (services, pipelines, message buses, APIs, dashboards) and Azure ML workspaces (pipelines, models, endpoints), and metadata-driven frameworks (one generic runner, one flow per configuration entry). Produces a business-rule register with VERIFIED / CONFLICT / CODE-ONLY / DOC-ONLY / CONFIG-ONLY / DEAD / UNRESOLVED statuses, a dependency graph, and inventory with real usage, all with code locators. Use when the user has legacy code and asks what these stored procedures do, which rules are missing from the spec, which tables are orphan, or how to prepare for Lakebridge. Does not convert code and does not replace Lakebridge Analyzer."
compatibility: "Runs outside Databricks. Filesystem; Python 3.9+ for scripts/orchestration_steps.py and scripts/expand_flows.py (stdlib). Lakebridge Analyzer needs the Databricks CLI with a signed-in workspace."
metadata:
  version: "0.5.1"
  parent: discovery-intake
---

# Legacy ETL archaeology — what the code does, and what nobody wrote down

| Reads legacy code | Answers | Does not |
|---|---|---|
| **Lakebridge Analyzer** — `databricks labs lakebridge analyze --source-directory … --report-file … --source-tech … --generate-json true` | how many objects, what kind, how complex, what depends on what | what a rule *means*, whether it is documented, whether it is wanted |
| **this skill** | the rule register — status taxonomy, identifier anchors, calibration — on DW/ETL artifacts and application code, on top of Analyzer output where there is one; the data-surface inventory; emits the registers the assessment needs | conversion (Transpiler), platform design (`assessment-synthesis`) |

Schemas and record budget:
`../discovery-intake/references/run-layout.md`. Rules 1–3 of `discovery-intake` apply.

## The rule that matters most: code first, documents second

**Never read documentation and code in the same pass.** With both in context the model uses the
docs to interpret the code and produces a seamless spec — seamless exactly where the system drifted
from its documentation. Derive rules from code alone; then load `requirements.jsonl` or the docs and
diff; record every disagreement as `CONFLICT` and never resolve it yourself. Exception: a glossary
or data dictionary may be loaded first — names, not behaviour.

`CONFLICT` and `CODE-ONLY` are the highest-value output of the whole assessment. `sp_Calc_Daily_Revenue`
excludes `store_cd = 'HCM-99'`; the spec never mentions it; Lakebridge will transpile the predicate
faithfully and nobody will ask why. This skill exists so that someone asks.

## Running Lakebridge Analyzer

Measured on v0.15.2; each point cost a failed run to learn.

- **It needs a signed-in Databricks workspace**, although it reads only local files — without one it
  fails at once ("cannot configure default credentials"). Ask for the workspace first.
- **Put every setting on the command line** — `--source-directory`, `--report-file`, `--source-tech`
  (the exact label, e.g. `"MS SQL Server"`; `--help` lists them) — or it stops at a prompt nobody
  answers. The report's folder must exist; write it inside the project.
- **Exit 0 does not mean it worked.** Read the output: "Analysis failed" is a failure, whatever the
  exit code, and its report is not a complete inventory. `--generate-json true` failed on a
  `TRUNCATE` (its own schema lacks the action) where the `.xlsx` alone completed.
- **One `--source-tech` per report.** Say which technology a report covered; SSIS, SSRS and other
  artifacts need their own runs.
- Installing it (`databricks labs install lakebridge`, ~1 GB, local) is the user's decision.

## Inputs

Exported object scripts (one file per object — run the Analyzer on that folder, register the JSON
as `src-analyzer-01`) · SSIS `.dtsx` / Informatica XML / DataStage `.dsx` / ADF JSON / Synapse
workspace artefacts (from Git, or exported from live mode) · scheduler
exports (`msdb.dbo.sysjobs/steps/schedules/history`, Control-M, Synapse triggers + pipeline runs) —
the real DAG and **actual durations** · report definitions (`.rdl`, Cognos) — rules that live in
no procedure · usage logs (Query Store, DBQL, AWR, `ExecutionLog3`, `sys.dm_pdw_exec_requests`) —
the only basis for `orphan` · config table contents.
Export queries and where rules hide per artifact: `references/dw-artifact-guide.md`.
**Azure ML workspaces** — pipelines, components, registered models, endpoints, data assets: the
listing commands, where rules hide (label definitions, scoring thresholds, training/serving skew)
and what a `model` record must name before anyone moves it — `references/ml-estate-guide.md`.
**Application code** — services, stream processors, bus producers and consumers, API handlers,
dashboard code, CI and release scripts, and the tests and demo scripts that exercise them: where
data lives and leaves, the serving layer, and how to run it — `references/app-estate-guide.md`.

## Procedure

**0. Inventory backbone.** Load Analyzer JSON into `inventory.jsonl` (`complexity_source: "analyzer"`)
and `dependency_edges.jsonl`, locator = report row. Supplement edges the Analyzer misses (dynamic
SQL, linked servers, SSIS variables) as `kind: inferred`. No Analyzer output → build the inventory
from scripts, leave `complexity: null` (or `complexity_source: "manual"` and say so in `review.md`
and the report), and state in `review.md` that the Analyzer was not run.

**0a. Orchestration steps come from the script, not from reading.** When the project holds
Synapse / ADF pipelines or Azure ML pipelines (Git or a live export), run
`python3 "<directory>/scripts/orchestration_steps.py" <project root> > <run>/tools/steps.tsv` and
make **every row** one `dependency_edges` record (`kind: calls`, from the pipeline to the
procedure / notebook / pipeline / `job`, locator from the row); a `job` row with no inventory
record gets one. A row with `unresolved` is not a target yet: an expression (`@item().proc`) is
resolved from the config that drives it — one edge per target it takes — and an `ambiguous:` job
is named from `az ml job show` or the YAML; what stays unresolved is named in `review.md`. Read
the JSON by eye for rules, expressions and steps the script does not know, never instead of it:
shared steps (logging, watermarks) and the live export's flattened shape are what reading drops.
Before writing, each pipeline has **at least** the script's `calls` edges; an edge it does not
list is added with its locator and named in `review.md`, with any row you deliberately left out
and why.

**0b. Data surfaces (application code).** Every place the code writes or publishes data is an
`inventory` record — file stores, queues, logs, caches, object storage, exports — with
`holds_pii` and `erasure_reaches` (`references/app-estate-guide.md` §1). So is every API endpoint
and dashboard view, with what it reads and what it serves when its source fails (§2). A store
missing from the inventory is a store no erasure, retention or migration decision covers.

**0c. Names are identifiers.** An inventory `name` is the object's own identifier as the source
spells it (`PL_Master_Daily`, `quality-defect-training`, `pool.schema.table`, a folder path) —
never a description or a qualifier: `quality-defect-training (schedule quality-defect-monthly)` is
wrong; the schedule goes in `schedule`, the explanation in `meaning`. Other runs, the reviewed
registers and Lakebridge join on the name.

**0d. Metadata-driven frameworks.** One generic runner called with an entry (`item()`, a row, a
file) from a loop over a list kept as data is N flows, not one pipeline. Recognise it, write
`framework` on the runner's inventory record — the mapping from the keys the runner's code reads,
with a locator — and run `"<directory>/scripts/expand_flows.py" expand <run-dir> <runner-id>`, where it
is, never copied. Never count the flows or write them yourself while the script can read the
entries: its summary goes into `review.md`, each list once with its count and first ten, and its
files into the manifest. Check that the routing covers every entry: the summary's `unrouted` is an
entry nothing routes. Forms, the description, routing, fallback:
`references/framework-guide.md`.

**1. Units.** One coherent behaviour a reviewer holds in their head; 10–20 rules, split above ~25.
Start on the **critical path** and behind the **most-used reports**, not alphabetically.

**2. Rules from code (docs out of context).** Each rule: `logic` (verbatim), `plain` (business
language — *what*), `anchor` = named identifier + content hash (**never line numbers alone** — they
break silently on the first reformat; keep them in `locator` for convenience), `config_driven`.
Look for the classes DW code hides best: filters that are business decisions (`status <> 9`, date
windows); **join type as a rule** (`INNER JOIN dim` silently drops unmatched facts → rule *and*
finding); tie-breaks (`ROW_NUMBER … ORDER BY updated_at DESC`); `ISNULL(x,0)`; currency / unit /
timezone conversions and where the rate comes from; hard-coded lists; dynamic SQL (dependencies
hidden); cursors and full rebuilds (findings with critical-path impact); in-place `UPDATE` of
staging data before downstream reads it.

**3. Diff and assign `rule_status`.** Code wins on behaviour, documents win on intent.

| Status | Meaning | Action |
|---|---|---|
| `VERIFIED` | code and docs agree — needs a code locator; `write_records.py` refuses it on document evidence alone | build; no expert time |
| `CONFLICT` | disagree | top question for a domain owner |
| `CODE-ONLY` | code does it, no doc mentions it | usually the largest group; owner review or a test |
| `DOC-ONLY` | documented, not (yet) matched to code — every rule taken from a document starts here | cut, or lives elsewhere (report filter? Excel?). Still `DOC-ONLY` when a different mechanism has a similar effect — name it in `plain`, raise a question |
| `CONFIG-ONLY` | lives in configuration data | capture the data; find who can change it |
| `DEAD` | unreachable — never scheduled, called, or read | confirm with usage log, exclude |
| `UNRESOLVED` | needs a human who knows the business | blocked; track the owner |

**Read what a delete removes before calling it a retention `CONFLICT`.** A document that says
data is kept ("we never delete", "kept seven years") conflicts only with a delete of THAT data.
Before you write the `CONFLICT`, quote the predicate in its evidence, with a locator: the
`WHERE`, the `preCopyScript`, the retention parameter and its deployed value (step 4). A delete
limited to rows the document does not cover — archived staging batches, expired temp rows — is no
conflict; when it still contradicts, `plain` says why.

**4. Configuration data.** For every `config_driven` rule obtain the (masked) table content, record
effective values with a locator, and note who can change them. Check whether the code actually
*reads* the config it appears to be governed by. **A variable or setting resolves to its deployed
value, not its definition** — before concluding anything from one (a schedule, `run_as`, a pause
or enable flag, a catalog name), trace it through the bundle default, the target override, the
deploy script or taskfile, and CI (`--var`, `BUNDLE_VAR_*`, env); state the effective value **per
environment**, with a locator at the definition and at the assignment. Not traceable → say so and
raise a question; never fall back to the default (`app-estate-guide.md` §4).

**5. Dependencies, critical path, usage.** Complete edges from scheduler + code; generate the DAG
from the file. Per-step durations from job history → critical path; note full rebuilds. Usage →
`readers`, `last_read_at`; `orphan = true` **only** with a window ≥ 90 days covering a month-end and
a quarter-end — otherwise `orphan: null` + question ("year-end only?"). **Record the usage window
in `sufficiency.md`** (source, start, end, last restart if DMV-based — `dm_exec_*` resets on restart).
External consumers (ODBC/Excel, other apps) → `inventory` with `kind: external_consumer`.

**6. Findings and questions.** Silent data loss, hard-coded credentials, shared service accounts,
PII in clear text, cursors on large tables, timezone-naive timestamps, linked-server calls, double
invocations of the same load. For application code, also the serving layer and the platform
around it (`app-estate-guide.md` §2): numbers that trace to no query, silent fallbacks, state
shared across requests, import-time side effects, filters applied in one layer and not another,
and every store with `holds_pii: true` whose `erasure_reaches` is not `true`. Set each finding's
`layer`. **Look for the guard before rating:** when code looks dangerous, search for the flag,
condition or deploy setting that stops it running (an environment check, a target that pauses the
job) and name both in `detail`; severity is the risk that remains after the guard, and a guarded
destructive behaviour is still a finding, rated on that remainder. **Wiring is a fact; wiring
that carries risk is a finding:** for every external endpoint (queue, topic, SFTP, API, shared
storage) compare its resolved target per environment (step 4); a non-production environment on
the production resource with a state-changing use — a consumer that commits or acks, an SFTP move
or delete, a POST — is a finding even when guarded today; a read-only one is a fact
(`app-estate-guide.md` §5). **Sweep for destructive statements, scheduled or not:** read every
pipeline, procedure, notebook and script for `TRUNCATE`, `DELETE`, `DROP`, a `MERGE` that deletes,
an overwrite write mode and a Copy sink's `preCopyScript`. One that reaches a production target is
a finding of severity high or above (`category` ops or data_quality), naming the statement, the
target and what runs it — a trigger, a caller, or nothing (run by hand); it stays a finding when
guarded. A pipeline nothing triggers is read like the rest, not only asked about. A finding's `impact` says what it changes in the decision this report serves (`intake.md` Axis C) —
in a migration a wave, a disposition, a test, a prerequisite; in a cost review a backlog item or
its order; one that changes nothing is still recorded (the register and the workbook
keep it) and `assessment-synthesis` marks it `none`, out of the report. Record every rule: the
register is not the report — a rule reaches the Plan step as a proposed test for its table, and
a rule left out is a test nobody writes. Every `CONFLICT`, high-impact `CODE-ONLY`, ownerless
`CONFIG-ONLY`, and `orphan: null` → an open question with a named role and a default; top 3–5 to
the user.

**7. Reproduce (optional, bounded).** Where the project ships tests, a demo or seed data, run them
to turn a behaviour claim into `reproduced` evidence — races, fallbacks, deletions that miss a
store. Sample or fixture data on this machine only, never a client system; ask before anything
long-running; record each run in `manifest.json` `executions[]` (`app-estate-guide.md` §3). Say in
`review.md` which findings stayed unreproduced and why.

## Calibrate, then output

Before 87 procedures, do one well-documented unit, diff, have the client's expert correct it;
report the correction rate in `review.md`. Output under `runs/<run>/`: `business_rules`,
`inventory`, `dependency_edges`, `findings`, `open_questions`, `manifest.json`, `review.md` (lead
with the `rule_status` distribution — the real progress metric). The rule register tells the
Transpiler stage what to test: every `CODE-ONLY` and `CONFLICT` becomes a characterization or
reconciliation check.
Records go in through the pack's `discovery-intake/scripts/write_records.py` — from this skill's
`directory`, `"<directory>/../discovery-intake/scripts/write_records.py"` — run where it is, never copied.

## Related skills

`discovery-intake` (why and what to read) · `requirements-extraction` (the documented side of the
diff) · `assessment-synthesis` (turns the rule register into dispositions and waves) · Databricks'
own `databricks-pipelines` and `databricks-jobs` (where rebuilt logic and the DAG land), when listed.

## References

`../discovery-intake/references/run-layout.md` (required) · `references/app-estate-guide.md` —
data surfaces, the serving layer and running it, for application code · `references/framework-guide.md` — a metadata-driven framework read as one
pipeline per configured flow: the forms, the `framework` description, `scripts/expand_flows.py`, the
fallback · `references/dw-artifact-guide.md` —
where rules hide in T-SQL / Synapse (the pool's DDL, pipelines, notebooks, linked services,
triggers) / SSIS / SQL Agent / SSRS / Informatica / Oracle / Teradata, export queries, the
month-end trap · `references/ml-estate-guide.md` — an Azure ML workspace as inventory: pipelines,
models, endpoints, data assets, and the rules in preparation and scoring code.
