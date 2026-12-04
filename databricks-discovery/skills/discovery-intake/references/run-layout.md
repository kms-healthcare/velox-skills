# Run layout, register schemas, and record budget

One principle: **machine-readable first, human-readable second**. Registers are JSONL (one record
per line) so they diff, merge, and feed the next skill. Everything a person reads — the workbook,
the report, the docx — is **generated** from them by
`assessment-synthesis/scripts/build_deliverables.py`. Nobody hand-writes a report.

Records link by `id`. Prefixes: `FR-` functional, `DR-` data, `SEC-` security, `NFR-`
non-functional, `SCOPE-`, `INT-` integration, `BR-` rule, `obj-` inventory, `FND-` finding,
`OQ-` question, `src-` source, `RDY-` readiness.

## Layout

```
assessment/<project>/
├── intake.md · source_request.md · sufficiency.md
├── author-sections.md    # the report's five prose sections — one per project, every run edits it
├── system-tables/<date>/<env>/<view>.json   # a cost review's reads, saved by Velox before the turn — evidence, never edited
│   ├── <env>/estimate/<view>.json           # Velox's estimate where billing was refused — not billed, never edited
│   └── <env>/governance.json                # tag keys, whether an owner is recorded, cost alerts — never edited
├── registers/            # source of truth — only a human merges here
│   ├── source_systems.jsonl      # first: one per system the code and documents reach (SYS-<n>)
│   ├── requirements.jsonl        business_rules.jsonl     inventory.jsonl
│   ├── dependency_edges.jsonl    findings.jsonl           open_questions.jsonl
│   └── rationalization.jsonl · readiness.jsonl   (set by assessment-synthesis)
└── runs/<date>_run-NN/   # the agent writes here, never into registers/
    ├── manifest.json     # sources (path + sha256), external access, counts — scripts/write_manifest.py
    ├── *.jsonl           # new / changed records only, status = extracted
    └── review.md         # one page for the reviewer

# next to the project dir, generated:
discovery-<project>.xlsx · assessment-report.md · assessment-report.docx
```

Sources are **referenced by path + sha256 in `manifest.json`**, not copied. Only originals that may
move (email bodies, chat exports) get a copy under `sources/`.

**What else a run folder may hold — and nothing else:** `logs/` (what was executed: pytest, a
repro, posture — `exec-NN-<what>.log`), `tools/` (helper scripts and record drafts you wrote for
THIS run: a repro; a JSON array under `tools/` fed to `write_records.py` is deleted once it is written), and what a pack script writes there
by design (`posture.json` from security-posture — its findings cite it as their locator). A cost
review's reads, and the workspaces it could not measure, are Velox's files under `system-tables/`,
not the run's.
`author-sections.md` is not a run file: it lives once in `assessment/<project>/`. No `scripts/` beside the project files, no `security/` or other sub-run (every
pack script takes `--out <run dir>` and writes INTO it), no `sources.sha256` sidecar (the manifest
already carries the hashes — `scripts/write_manifest.py` writes them), no `worker-notes/`. Measured 2026-10-08 across three runs of the same
repo: each invented its own layout, and the reviewer and the generator met a different tree every
time. Records go in through `scripts/write_records.py` (discovery-intake), never by a script that
holds them.

**Running a pack script.** Every pack script runs by its path in the pack, where it is — never
copied into the project. Wherever a skill says `python3 <script>`: on Windows use `py -3 <script>`
when `python3` is missing or is the Microsoft Store stub (`python3 --version` fails, prints
nothing, or opens the Store — treat that as no Python). Neither works, or the script is refused or
fails → stop and hand off (`discovery-intake` › "Blocked mid-run"); never write a replacement and
never install a runtime into the project.

## Record budget — cost discipline

| Field | Limit | Why |
|---|---|---|
| `evidence[].excerpt` | ≤ 120 chars | The locator is the proof; the excerpt is a hint |
| `evidence[]` per record | 1, or 2 when two sources agree; conflicts go in `conflicts[]` | A third quote adds cost, not certainty |
| `findings.detail`, `requirements.statement` | ≤ 300 chars | If it needs more, it is two records |
| `open_questions` sent to the user per turn | ≤ 5 | The rest stay in the register |
| Reports | **one**, generated — built twice: the DRAFT (`--include-unreviewed`, labelled) right after the registers, the final from `registers/` when the person says "regenerate"; author fills `## decision`, `## architecture`, `## roadmap`, `## drivers`, `## risks` in an `author-sections.md` passed to the generator | Writing a second report by hand doubled the output last time and added nothing |
| Author sections | `decision` ≤ 400 · `architecture` ≤ 500 · `roadmap` ≤ 400 · `drivers` ≤ 300 · `risks` ≤ 400 words (the generator warns past these) | Uncapped, they grew to 1,900 words and pushed the report past twelve pages. Prose past the budget is description; a decision is short |
| The chat reply | ≤ ~300 words: conclusion · files written · ≤ 5 questions · what you did not conclude | The report and workbook are the deliverables. Restating them in chat is a third copy that carries no locator |

## Three fields every register carries

| Field | Values | Rule |
|---|---|---|
| `evidence[].kind` | `stated` · `reproduced` · `inferred` · `external` | Conclusions rest on `stated` or `reproduced`. `reproduced` = observed by running it on sample data (see `legacy-etl-archaeology/references/app-estate-guide.md` §3); its locator is the run log line, and the run is in `manifest.json` `executions[]` — it outranks `stated` for a claim about behaviour. `inferred` always raises an open question. `external` (a law, vendor docs) may support a finding's *impact* or a requirement's rationale, never a fact about the client's system, and names its reference |
| `evidence[].locator` | `file:line` · `p.N §x` · `speaker, date, hh:mm:ss` · `sheet!cell` · `ticket-id` · `object_name` | Openable in 5 seconds. **No locator, no record**. A file path is relative to the project root (the folder that holds `assessment/`), so a reviewer's viewer can open it at the line; a workspace observation is the call that reproduces it (`GET /api/…  → key=value`) |
| `status` | source systems · requirements · rules · inventory · findings · edges: `extracted` → `reviewed` → `confirmed` · `rejected` · `deferred`. rationalization · readiness: `extracted` → `reviewed` (the reviewer may change `disposition` / `score` in the same write) · `rejected`. open_questions: `open` → `reviewed` (approved to ask, still open) · `answered` (+ `answer`) · `rejected` (dropped) — never `deferred` | The agent sets only `extracted` (`open` for questions); humans move it — in Velox from the Assessment session's **Assess** step (a chat on the project: the **Discovery** section), which writes the decision into `registers/` (replace by `id`; `object_id` for rationalization, `dimension` for readiness, `from`→`to`:`kind` for edges) and stamps `reviewed_by` / `reviewed_at`. A question counts as open until `answered` or `rejected`, so a `reviewed` one still goes to its person. `rejected` keeps a record out of every deliverable |

Also: `confidence` 0–1 (orders review, never skips it), `inferred` bool, `conflicts[]` (kept apart from
evidence — disagreement is a finding, not proof).

## Every reviewed record explains itself

A person decides each record of `source_systems`, `requirements`, `business_rules`, `inventory`,
`dependency_edges`, `findings` and `open_questions` on a card, in the chat or from the report — and all
three show the SAME fields, written by the run, never improvised by the chat (velox-spec
`databricks-guided-review`). `write_records.py` refuses a record of those registers without them.

| Field | Budget | What it answers |
|---|---|---|
| `meaning` | ≤ 160 chars | What is this, in the client's business words — not its technical name again |
| `impact` | ≤ 160 chars | What accepting it means for the migration (what gets planned, built, tested). Optional on plain facts (`inventory`, `dependency_edges`) |
| `risk` | ≤ 160 chars | What goes wrong if this decision is wrong. Optional on plain facts |
| `recommendation` | `{"decision": "accept\|reject\|defer", "reason": ≤ 120 chars, "confidence": "high\|medium\|low"}` | What you would decide and why. Confidence is a WORD a reviewer can weigh, never a number, and it FOLLOWS THE EVIDENCE: `high` for what was measured or read verbatim, `medium` for one source, `low` for inferred. `defer` when the client has to answer first (name the OQ); `reject` when the evidence does not support the record. Optional on plain facts — a table and its row count need no judgement; a doubtful object still gets one |

The card marks the recommended decision as its first button and offers "Accept recommended (n)" per
register for the records recommended `accept` — so a weak `high` costs the reviewer a wrong bulk accept.
Say `medium` when one source supports it, `low` when it is inferred.

## Schemas (one example each)

```json
// source_systems.jsonl   WRITTEN FIRST — one per system the code and documents reach; every inventory object names its `system`
// engine ∈ postgresql|mysql|sqlserver|oracle|synapse|snowflake|teradata|redshift|db2|hive|files|api|… as the code names it
// host / port / database as the code or config names them, null when not found — NEVER a user, a password, a token or a DSN:
// write_records.py refuses the record (by key), and so does the desktop's register reader. The sign-in is the person's, later, in Scope.
// optional environments {"<env>": "<resolved host / topic / path>"} — an external endpoint's target per environment, from the
// deployed value (legacy-etl-archaeology app-estate-guide §4–5); a non-prod entry equal to prod's is checked for risk there
{"id":"SYS-1","name":"orders","engine":"postgresql","host":"pg-prod.client.local","port":5432,"database":"orders",
 "role":"system of record for POS transactions","evidence":[{"source_id":"src-etl-01","locator":"etl/load_orders.py:14","excerpt":"host='pg-prod.client.local'","kind":"stated"}],
 "meaning":"The PostgreSQL database that holds every order the shop takes",
 "impact":"Becomes a source to migrate; its tables are planned in the first wave",
 "risk":"If it is not the system of record, the plan copies a replica",
 "recommendation":{"decision":"accept","reason":"the orders load reads it every run","confidence":"high"},
 "status":"extracted"}
// every record of the seven reviewed registers carries meaning / impact / risk / recommendation like this one (table above);
// the examples below leave them out for brevity

// requirements.jsonl   type ∈ functional|data|security|nonfunctional|scope|integration ; priority only if a source states it
{"id":"FR-01","type":"functional","title":"Net revenue excludes returns ≤7 days, status 9, store HCM-99",
 "statement":"Daily net revenue = valid transactions minus returns within 7 days; status 9 and HCM-99 excluded.",
 "domain":"sales","priority":null,"status":"extracted","confidence":0.9,"inferred":false,
 "evidence":[{"source_id":"src-sp-014","source_type":"code","locator":"sp_Calc_Daily_Revenue.sql:45-52",
              "excerpt":"WHERE t.status <> 9 AND t.store_cd <> 'HCM-99'","kind":"stated"}],
 "conflicts":[{"source_id":"src-spec-2016","locator":"§4.1","note":"spec mentions none of the three"}],
 "open_questions":["OQ-07"],"related_rules":["BR-012","BR-013"],
 "target_mapping":{"layer":"silver","object":"<catalog>.silver.transactions"},"owner":null,
 "extracted_by":"requirements-extraction@0.2.0","extracted_at":"2026-09-14T09:12:00+07:00"}

// business_rules.jsonl   rule_status ∈ VERIFIED|CONFLICT|CODE-ONLY|DOC-ONLY|CONFIG-ONLY|DEAD|UNRESOLVED
{"id":"BR-012","name":"Exclude test transactions","logic":"status <> 9",
 "plain":"Transactions with status 9 are test data and never count as revenue",
 "anchor":{"identifier":"dbo.sp_Calc_Daily_Revenue","hash":"a3f9…"},
 "evidence":[{"source_id":"src-sp-014","locator":"sp_Calc_Daily_Revenue.sql:45","kind":"stated"}],
 "rule_status":"CODE-ONLY","in_spec":false,"config_driven":false,
 "requirements":["FR-01"],"open_questions":["OQ-07"],"status":"extracted"}

// inventory.jsonl   kind is one of three layers, and nothing else (write_records.py refuses the rest):
//   data       table|view|materialized_view|sequence|file_store|file_dataset|queue|topic|log|object_store|model   — what the migration moves (a model: trained by a pipeline, read by an endpoint)
//   workloads  procedure|function|ssis_package|etl_job|pipeline|notebook|job|service|cache                 — what produces it
//   consumers  report|dashboard|external_consumer|api_endpoint|ui_view|application|export|feed             — what reads it
//   ONE RECORD PER DATA OBJECT: five topics are five records, never "topics a, b and c" (the Scope step ticks each in or out)
// every store also carries holds_pii (bool|null) and erasure_reaches (bool|null) — null raises an open question
// complexity_source ∈ analyzer|manual|null — a manual tier is triage, never presented as measured
{"id":"obj-0087","kind":"table","name":"MP_DWH.dbo.STG_POS_TXN","system":"SYS-1","layer_guess":"bronze",
 "row_estimate":730000000,"size_gb":412,"writers":["obj-0031"],"readers":["obj-0044","obj-0112"],
 "last_read_at":"2026-09-09","last_write_at":"2026-09-13","orphan":false,
 "pii_candidates":[],"complexity":null,"complexity_source":null,"disposition":null,
 "evidence":[{"source_id":"src-usage-01","locator":"querystore_396d.csv:row 3","kind":"stated"}],"status":"extracted"}
// every record may carry owner (a person or role who answers for it) — the workload catalogue counts the ones without
// pipelines add: schedule, avg_runtime_min, run_as, reads[], writes[] ; reports add: consumers[], exec_count_90d, last_exec_at
// a flow of a metadata-driven framework is a pipeline written by legacy-etl-archaeology/scripts/expand_flows.py (by hand only in framework-guide.md's fallback):
//   adds runner (the runner's id), config_entry (the entry's locator), source_query, load, enabled ; reads[] / writes[] hold
//   names as configured (edges carry the ids) ; the runner carries `framework`, the description the script reads
//   (legacy-etl-archaeology/references/framework-guide.md §3)
// api_endpoint / ui_view add: reads[], fallback (what it serves when its source fails or is empty), consumers[]

// dependency_edges.jsonl   kind ∈ reads|writes|triggers|calls|depends_on — draw the DAG from this, never by hand
{"from":"obj-0031","to":"obj-0087","kind":"writes","evidence":[{"source_id":"src-ssis-01","locator":"pkg_pos_load.dtsx:18","kind":"stated"}]}

// findings.jsonl   severity = the risk left after any guard (a flag, condition or deploy setting that stops it running) — `detail` names the guard, or says there is none; a setting is judged on its effective value per environment, not its definition
// severity ∈ critical|high|medium|low ; category ∈ data_quality|logic|security|cost|performance|governance|scope|dependency|documentation|concurrency|ops
// cost / performance findings (cost-performance) add saving {amount, currency, per, basis: "list price"} | null, and trade_off
//   and the FinOps Framework place: finops_domain ∈ understand|value|optimize|manage ; finops_capability (the capability's
//   exact name, e.g. "Workload Optimization") ; lever ∈ usage|rate|architecture, set only when finops_domain is optimize, else null
//   (the cost-performance skill's mapping table) — all three optional on older records; an open question may carry
//   finops_domain and finops_capability too
// layer ∈ ingest|store|transform|serving|ops ; migration_disposition ∈ resolved-by-target|carried|redesign|none|null — set only by assessment-synthesis; `none` = changes nothing in the migration, kept in the register and the workbook, out of the report — except critical/high and security findings, which stay in the report whatever their disposition
{"id":"FND-03","severity":"high","category":"data_quality",
 "title":"3% of POS transactions dropped silently by INNER JOIN to DIM_STORE",
 "detail":"sp_Calc_Daily_Revenue:61 INNER JOINs dim_store; no unmatched handling, nothing logged.",
 "impact":"Reported revenue understated by unmatched share; magnitude needs profiling (L3).",
 "evidence":[{"source_id":"src-sp-014","locator":"sp_Calc_Daily_Revenue.sql:61","kind":"stated"}],
 "requirements_raised":["DR-01"],"questions_raised":["OQ-11"],"layer":"transform","migration_disposition":null,"status":"extracted"}

// open_questions.jsonl   ask = a person (role + "(name: ?)" if unknown), never a department
// status ∈ open|reviewed|answered|rejected — reviewed = approved to ask, still open; answered carries `answer`; never deferred
{"id":"OQ-07","question":"Is HCM-99 still excluded from revenue? Since when, and who owns the rule?",
 "why":"In code, not in spec; affects the largest store code.",
 "evidence":[{"source_id":"src-sp-014","locator":"sp_Calc_Daily_Revenue.sql:52","kind":"stated"}],
 "ask":"Head of Accounting (name: ?)","default":"Keep current behaviour; mark CONFLICT",
 "impact_if_wrong":"high","blocking":["FR-01","BR-014"],"status":"open","answer":null}

// rationalization.jsonl   disposition — data: migrate|modernize|retire|defer|keep (keep = a system of record that stays in the source database for this wave, read and written there) ; workloads: convert|rewrite|retire|keep ; consumers: repoint|replace|retire ; a `model` is always defer (the ML team moves it) ; set by assessment-synthesis, changed by the reviewer on the Scope step
// a flow's row carries runner ; a framework's rows (flows, runner, dispatchers) are written by expand_flows.py decide
// status ∈ extracted|reviewed|rejected — the reviewer may change `disposition` when marking reviewed
// notes = the one-line reason for the disposition; a row an accepted scope requirement or an answered question drove cites its id in evidence (assessment-synthesis §1)
// target_component = what it becomes on the target (placeholders until agreed) — the report's component mapping
{"object_id":"obj-0087","kind":"table","name":"MP_DWH.dbo.STG_POS_TXN","disposition":"migrate","wave":1,"target_component":"<catalog>.bronze.pos_txn (Lakeflow Connect)",
 "criteria":{"used":true,"usage_window_days":396,"covers_month_end":true,"complexity":null,"complexity_source":null,
             "on_critical_path":false,"rule_status_max":"CODE-ONLY","owner_agreed":null},
 "evidence":[{"source_id":"src-usage-01","locator":"querystore_396d.csv:row 3","kind":"stated"}],"blocking":[],"notes":null}

// readiness.jsonl   dimension ∈ data|logic|governance|security|operations ; set only by assessment-synthesis
// score 1–5 counts only with a locator; security counts only with basis sat|workspace ; unscored → score null + needs
// status ∈ extracted|reviewed|rejected — the reviewer may change `score` when marking reviewed
{"id":"RDY-security","dimension":"security","score":null,"basis":"code","needs":"a SAT run on the target workspace",
 "rationale":"Shared service account and plaintext secrets found in code; posture itself not observed.",
 "evidence":[{"source_id":"src-cfg","locator":"config/app.yml:12","kind":"stated"}],"status":"extracted"}

// manifest.json   external_access lists every call beyond local files (endpoint, statement, rows) — empty = pure file read
// executions[] lists every command the agent RAN against the project (command, cwd, data, exit, log) — the basis of `reproduced`
{"run_id":"2026-09-14_run-07","skill":"requirements-extraction@0.2.0","model":"<model id>","project":"minhphat-migration",
 "sources_read":[{"source_id":"src-sp-014","path":"<path>/sp_Calc_Daily_Revenue.sql","sha256":"…","bytes":18402}],
 "sources_requested_not_available":["src-querystore"],"external_access":[],
 "executions":[{"command":"pytest -q tests/","cwd":"<project>","data":"repo fixtures only","exit":0,"log":"runs/2026-09-14_run-07/exec-01.log"}],
 "counts":{"requirements":12,"business_rules":31,"findings":4,"open_questions":9},
 "notes":"Docs loaded after code (code-first rule)."}
```

## Markdown templates

**`intake.md`**
```markdown
# Intake — <project>  (run-NN, <date>)
## Team knowledge — answered (src-hub-01…) · none on record (asked <date>) · unavailable: "<its message>"
## Axis A — type:  primary **<type>** `inferred|stated` — <driver, locator> · secondary <type> · to confirm: OQ-xx
## Axis B — inputs per source system
| System | Level | In hand (source_id) | Missing to reach next level |
## Axis C — decision
> This report is for **<who>** to decide **<what>** before **<when>**.  `assumed|stated` — OQ-xx
## Blocking questions this turn (≤5)
```

**`source_request.md`** — tiers *Required / Recommended / Optional*; columns
`# | Ask for | Source | Why | How to obtain | Client owner | Status (✅ src-id · ⏳ requested <date> · ❌)`.
Line 1 is always the access request. **Ask for** is what the client sends, in at most 40
characters of plain words ("Query history, 90 days", "Row counts and table sizes"): no tool,
view or table name, no code. **Client owner** is a role ("Data warehouse lead"); add the name only
when it is known.

**`sufficiency.md`** — `| Conclusion needed | Evidence required | In hand | State ✅⚠️❌ | If missing |`.
Always include a **Usage window** row: log source, start, end, and the last service restart when
any usage comes from DMVs (`dm_exec_*` resets on restart). **Conclusion needed** is a short noun
phrase a sponsor would ask about ("What can be retired"). **If missing** is one short sentence with
a subject, saying what cannot be decided and why, codes last in parentheses.

### Words a reviewer reads

`source_request.md` and `sufficiency.md` are shown in the Assess step to a reviewer who is not a
data engineer, and copied to the client. Write their cells for that reader:

- A full short sentence, never a note. "Backfill unsized (R5)" → "We can't size the history to
  copy yet: no row counts or table sizes (R5)."
- Plain words first, codes last. R-, OQ-, FND- and SYS- ids go in parentheses at the end, never
  alone and never as the subject.
- No field names, values or code in a cell: not `orphan: null`, not `defer` in backticks. Say
  what it means: "No table can be called unused: no query history was read."
- Name who acts when someone must: "the ERP DBA confirms…", not "to be confirmed".
- Keep every number, name and id when rewording; the table's columns and the ✅ ⚠️ ❌ marks stay
  exactly as above, because the app reads them.

**`review.md`** — one page: read (sources, order) · produced (counts) · **needs a human now** (≤5) ·
`rule_status` distribution · unsure (confidence < 0.6) · **what was run, and which findings stayed
unreproduced and why** · **deliberately not concluded** · how to merge.

**`assessment/<project>/author-sections.md`** (input to the generator; one per project, so the final
"regenerate" and the next run find the same file — measured 2026-10-09: three runs put it in three
places, and a generator that cannot find it fills each section with "not provided" and still
builds; now only the DRAFT does — the final refuses, exit 4) — five headings, prose only:
`## decision` · `## architecture` · `## roadmap` · `## drivers` · `## risks`.
