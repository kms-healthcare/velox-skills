---
name: assessment-synthesis
description: "Turn completed discovery registers - requirements, business rules, inventory with usage, dependencies, findings, open questions - into decisions: a rationalization matrix (migrate / modernize / retire / defer per data object, convert / rewrite / keep / retire per workload, a metadata-driven framework's flows decided per runner), estimate drivers, target-architecture outline, risks, and the client deliverables generated from those registers (Excel workbook, assessment report in Markdown and .docx) with an evidence-sufficiency appendix. Use when asked to write the assessment report, decide what to migrate and what to retire, estimate the migration, or build the roadmap. The registers must already exist - this skill does not extract requirements or read code."
compatibility: "Python 3.9+ for scripts/build_deliverables.py; openpyxl for the .xlsx (without it only the workbook is skipped); pandoc optional for .docx."
metadata:
  version: "0.12.0"
  parent: discovery-intake
---

# Assessment synthesis — from registers to decisions

Done means: the person in Axis C can make the decision in Axis C and defend it with evidence
someone else can check. Not: every template section has text. Twelve pages that settle scope beat
sixty that describe the current state.

**Nothing is hand-written except five author sections.** The workbook and the report are generated
by `scripts/build_deliverables.py` from `registers/`; you write `assessment/<project>/author-sections.md`
(one per project, never inside a run) with
`## decision` (≤ 400 words — the executive summary's recommendation), `## architecture` (≤ 500),
`## roadmap` (≤ 400), `## drivers` (≤ 300 — the cost estimate), `## risks` (≤ 400), and pass it in — the generator warns when a section runs over. Write for the client: name the
object ("the nightly orders load"), never the record id (`obj-38`) — the generator replaces
inventory ids with names anyway, and adds the table of contents. A statement with no
record behind it is either given a record (with a locator) or deleted. In `## architecture`, each
bullet opens with its topic in bold and one plain sentence a sponsor follows ("**ERP ingestion.**
ERP data arrives as changes instead of a nightly full copy."), and names the tool after it
(Lakeflow Connect, Auto Loader); the Assess step shows the topic and that first sentence. Schemas:
`../discovery-intake/references/run-layout.md`.

## Gate

**The first build is the draft; the final is registers-only.** Once the registers are written,
always generate — with `--include-unreviewed`, so the person reviews a report, not a promise — and
the generator labels the result a DRAFT. Never stop before the report "waiting for review", and
never present a draft as final (measured 2026-10-07: one run stopped, one shipped an unlabelled
`--include-unreviewed` build — two runs, two different deliverables for the same work). Re-run the
sufficiency check against Axis C first; a ❌ conclusion still gets its one-sentence section, and the
executive summary names the decision that cannot yet be made and the cost of waiting.

## 1. Rationalization matrix → `rationalization.jsonl`

**What the client already decided comes first.** Before proposing a single row, read the
project's `registers/requirements.jsonl` — the `reviewed`/`confirmed` records of `type: scope` — and
`registers/open_questions.jsonl` — the `answered` ones and their `answer`. They overrule every
default below: a component an accepted scope requirement retires or rebuilds is not `migrate` /
`convert` / `repoint`; tables an answer keeps in the source for this wave are not `migrate`
(`defer`, with the answer as the reason). A row such a record drives cites it — its id as
`source_id` in `evidence`, locator `registers/requirements.jsonl` or `registers/open_questions.jsonl`
— and every row carries a one-line reason in `notes`, whatever drove it.

| Disposition | Criteria — all with evidence | Typical share |
|---|---|---|
| **retire** | no readers in a usage window ≥ 90 days incl. month-end and quarter-end; on no scheduled path; no consumer claims it; **an owner has agreed or been asked** | 20–40% of a 10-year DW |
| **migrate** | used; low/medium complexity; rules `VERIFIED` or low-impact `CODE-ONLY`; no critical-path finding | the bulk |
| **modernize** | on the critical path with a structural finding (serial chain, full rebuild, cursor); or logic that belongs in Silver / metric views rather than N copies | 10–20%, most of the value |
| **defer** | blocked on a `CONFLICT`; owned by a system being replaced; outside the decision's scope | whatever is honest |
| **keep** | a system of record that stays in the source database for this wave — an answer or a scope requirement says so; migrated consumers read it, the app keeps reading and writing it there. Not `defer`: it is decided | what the decisions say |

Workloads and consumers, each with evidence:

| Layer | Disposition | Criteria |
|---|---|---|
| workload | **convert** | its code carries over translated, logic intact — a procedure, a notebook, a script |
| workload | **rewrite** | nothing to translate — an orchestration step, a Copy, SSIS — rebuilt natively (Jobs, Lakeflow) |
| workload | **keep** | stays where it runs and lands where Databricks reads it — a scope requirement or an answer says so |
| workload | **retire** | an accepted scope requirement retires it, or it is on no scheduled path and nothing calls it |
| consumer | **repoint** | reads the same data, now from Databricks — a report, an export, a feed |
| consumer | **replace** | a scope requirement rebuilds it — an app or an API on the target |
| consumer | **retire** | nothing will read it, and an owner agreed or was asked |

No `retire` without usage evidence — missing log → `defer` + question, and the report says how much
scope is undecided because of it. Objects with `CONFLICT` rules cannot be `migrate`: migrating a
disputed rule faithfully delivers wrong numbers with a certificate. Complexity used here must carry
`complexity_source`; manual tiers are triage and the report says so.

A `model` (Azure ML) is always `defer`, with the reason "moved by the ML team; the inventory is the
handover": the Scope step treats it as a data object, and one marked `migrate` would reach a wave
and be planned as a table.

## 1a. Frameworks — one decision per runner, a row per flow

A metadata-driven framework's flows (`inventory` records with `runner`, written by
`legacy-etl-archaeology`'s `expand_flows.py`) are decided together, never one by one by hand:

```bash
python3 "<directory>/../legacy-etl-archaeology/scripts/expand_flows.py" decide <run-dir> <runner-id> <default> --note "<why this default>" [--except <flow-id>=<disposition> …]
```

The default follows what the runner is:

| Runner | Default | Because |
|---|---|---|
| PySpark / Python notebook or script | `convert` | the entries are carried as configuration of a generic Databricks runner — the cheapest faithful path |
| a Copy activity (Data Factory, Synapse), SSIS | `rewrite` | there is no runner to move: native Databricks ingestion; name `keep` in the reason when the copy can stay and land where Databricks reads it |
| a procedure with dynamic SQL | `convert` | the procedure is translated like any other |

`--note` is the reason, kept in the `notes` of every flow the default decides — the place a reviewer
reads it; for a Copy it names `keep` ("…; keep if the copy stays in Data Factory and lands where
Databricks reads it"). `--except` only with evidence: a finding on the flow, a source Lakeflow Connect supports where the
framework's own handling is the weak part. A disabled flow is `retire` whatever the default. A
framework's disabled flows share **one** open question to the runner's owner, with their count and
the first ten, never a question per flow. The runner and its dispatchers follow their flows
(`convert` if any flow converts, `keep` if any keeps, else `retire`). A runner that retires while
some of its flows are `rewrite` keeps running in the source until those rewrites run in Databricks:
`decide` writes that into its target component and note, and the roadmap retires it after the last
rewrite's wave, never before. A flow whose entry is gone gets no decision; `decide`'s summary names
any that already had one (`gone_decided`), and `review.md` asks the reviewer to reject it with the flow. The report shows a
framework as one row with its count by disposition and each schedule its flows run on; the workbook
keeps one row per flow.

## 1b. Findings → what the migration does with each

Every finding gets a `migration_disposition` in `findings.jsonl`, with the target component or
design decision that justifies it:

| Disposition | Means | Needs |
|---|---|---|
| `resolved-by-target` | the target platform removes the defect by construction (a managed service replaces a hand-rolled one; Unity Catalog grants replace a shared account) | the component that resolves it, named |
| `carried` | the defect moves over as-is unless someone acts — a faithful migration reproduces it | an owner and a mitigation, and usually a requirement |
| `redesign` | the target must be designed differently for it — the pilot or a wave carries the change | the design decision, and the wave |
| `none` | true, and changes nothing in the migration: no wave, no disposition, no test, no prerequisite moves because of it | nothing — it stays in the register and the workbook, and out of the report |

A finding with no disposition is not done. The reader of the report decides scope, waves and
approach; a finding that changes none of them buries the ones that do, so `none` is not a
demotion but the usual fate of most findings — be strict about what earns the other three.
`none` hides detail, never a risk: a critical or high finding, and every security finding, stays in
the report whatever its disposition. `carried` findings are what a "just migrate it" plan
would ship; the report lists them first — in the top 5 risks, the debt register and the risk register.

## 1c. Readiness → `readiness.jsonl`

One record per dimension — `data`, `logic`, `governance`, `security`, `operations` — with a 1–5
`score`, the `basis` it came from, a one-line `rationale` and a locator. The generator enforces the
rules (`references/report-template.md`): no locator, no score; overall is the lowest dimension;
**Security is scored only from a SAT run or workspace evidence** — reading code finds gaps, it
cannot see the posture. The security record comes from `security-posture` (it computes the score
and lists what it could not assess); do not write `RDY-security` by hand — RUN it before this step:
with the bound workspace (then its options when permissions leave it unscored), with the client's
SAT results when they have them, and with `--iac <repo>` alone when there is no workspace yet. No
workspace bound and none offered → go back to `discovery-intake` Step 2 and ask for one first; only
a person's "we have none yet" makes "not scored — needs a workspace" an honest line in §7. Elsewhere, leave `score` null and write `needs` rather than guessing: "not scored —
needs a SAT run" is a finding the client can act on, a guessed 3 is not.

## 2. Waves and pilot

Order by dependency depth, business criticality, rule certainty. Give each object in scope its
`target_component` in `rationalization.jsonl` — the component mapping in §10 is generated from it. The pilot is **a business-visible
report of moderate complexity with a clean dependency cone** — the CFO's revenue report, not the
easiest table. Each wave: objects, data prerequisites (access, CDC, conflicts settled),
reconciliation baseline, exit criterion. Waves without prerequisites are fiction.

## 3. Estimate drivers, not prices (`## drivers`)

Object counts by kind × complexity (Analyzer) · **trial transpile rate on 10–20 objects across
tiers — run it during assessment; without it give a range and say so** · count of `CONFLICT` and
high-impact `CODE-ONLY` (calendar time with owners, not effort) · critical-path re-architecture items
· sources without CDC/watermark · `CONFIG-ONLY` migration · backfill depth × volume · missing
reconciliation baselines · consumers to re-point. Each with confidence and evidence; a driver from
L1 documents is labelled a guess. The cost estimate is these drivers plus a **range** and the
assumptions it rests on — the report labels it an estimate; the price is the delivery lead's.
`## roadmap` orders the waves into phases, each with its exit criterion. Each phase names the
schemas it covers by their real names as the inventory writes them (`mfg`, `wms`), beside the
business name — "Phase 1, wave 1: manufacturing (`mfg`) and the daily OEE dataset" — because the
Scope step's **Keep phase 1 only** finds the phase's tables by that schema name, and a run that
wrote only "manufacturing" gave it nothing to find (measured on `packaging-dwh`, 2026-11-02).
Write each phase as one `- ` bullet that opens with the phase in bold and ends
"Exit criterion: …": `` - **Phase 1, wave 1: manufacturing (`mfg`).** Build … Exit criterion: row
counts match. `` The Scope step reads the phases from that shape; a run that wrote them as
paragraphs with "Exit:" showed no phases (`packaging-dwh`, 2026-11-09).

## 4. Target architecture outline (`## architecture`)

Domain level unless names are verified. Catalog/schema topology with the trade-off stated;
medallion placement of the *classes* of logic found (landing → bronze; conformance and
`VERIFIED`/`CODE-ONLY` rules → silver; measures → **Unity Catalog metric views**; access views →
gold); ingestion pattern per source from its change-detection mechanism; orchestration shape from
the DAG — name the parallelisable branches; security inputs from findings (PII → tags, masks;
shared accounts → service principals per job). List the decisions that are the architect's.
Object names stay `<catalog>` placeholders until agreed.

## 5. Risks and requirements from findings (`## risks`)

Every finding with `severity ≥ high` → a risk row (owner, mitigation, deadline) and usually a
requirement (`SEC-`, `NFR-`, `DR-`). SAT checks → `SEC-` with the check id as locator;
client-owned shared-responsibility items → `NFR-` marked client-owned. Cost flags from the type
module with the breaker question and the client's answer.

## 6. Generate — draft, review, regenerate

One flow, every run:

1. **Draft.** Right after the registers are written, run the generator with `--include-unreviewed`.
   The report's title ends "— DRAFT, unreviewed" and a banner under it says *Draft built from N
   unreviewed records. Review them in Velox's Assess step, then ask for the final report.*
   (the generator adds both; without the flag there is no banner).
2. **Hand over.** The reply names the draft's paths, then guides the review: the ≤ 5 items from
   `review.md` to accept or reject first, in Velox (the Assess step; the Discovery section in a chat), and the
   sentence that closes the loop — *say "regenerate" (or "build the final report") when done*.
3. **Final.** On that message, first read what the question round settled: every question in
   `registers/open_questions.jsonl` that is now `answered`. (a) Rewrite all five author sections
   from those answers — the roadmap's Phase 0 lists no answered question, and a decision an answer
   made is stated, not asked. (b) Write a new run that re-proposes every record an answered
   question blocks (`blocking[]`) or that cites it — a business rule with the `rule_status` the
   answer gives it (any of run-layout.md's statuses: a CONFLICT it settles is no longer CONFLICT), a
   disposition the answer changes — each citing the question in `evidence`. You only propose: the
   person accepts them in the review, and until then the report shows such a rule as "answered —
   re-review pending". The generator warns when the roadmap still names an answered question.
   Then check that `author-sections.md` holds all five sections with text under each, none still
   opening with "Not agreed yet" (settle it from the review, or keep the report a draft) — the
   generator refuses a final build without them ("FINAL REFUSED: author sections
   missing: …", nothing written) — then run it again WITHOUT `--include-unreviewed`, from
   `registers/` only, and say what changed: records in (reviewed / confirmed) vs out (rejected,
   still `extracted`), questions answered. The final carries no banner; that is how a reader tells
   the two apart.

`load_skill` returned this skill's absolute `directory` — `scripts/` below is relative to THAT,
never to the project folder or the folder a shell happens to be in (measured 2026-10-06: an agent
probed `$S/plugin.json` and the wrong `skills/` path, got `Operation not permitted`, and gave up
on the generator). Run it as `python3 "<directory>/scripts/build_deliverables.py" …` from the
project root.

```
# 1. draft — always, right after the registers are written
python3 "<directory>/scripts/build_deliverables.py" assessment/<project> --include-unreviewed \
  --author-sections assessment/<project>/author-sections.md \
  --built-with "databricks-discovery <version> · Databricks agent skills <version> · Databricks CLI <version>"
# 3. final — when the person says "regenerate": same command without --include-unreviewed
# → discovery-<project>.xlsx · assessment-report.md · assessment-report.docx (pandoc)
```

Exit 3 (`UNFINISHED`) means the inventory has objects and `rationalization.jsonl` is empty: the
files were written, but the run is not done. Write the rationalization (§1, one record per
object), then run the same command again. Never report a run as done on exit 3.
Exit 4 (`FINAL REFUSED`) is the final build only: an author section is missing, empty, or still
opens with "Not agreed yet" — nothing was written. Write or settle the sections it names, then build
again.

The deliverables carry the KMS look (`scripts/theme.py`: Poppins, Electric Blue headers, zebra
rows, severity / status / disposition chips in the brand palette, a cover block on *Summary*;
`assets/reference.docx` gives the report the same face and an INTERNAL footer). Workbook headers
are plain English ("Impact if wrong", not `impact_if_wrong`); the registers keep their field
names — the Review panel keys on them. Add a new field: register name in the schema, label in
`theme.HEADERS`, nothing else.

`--built-with` names what the assessment was built on, under the report title, so a reader weeks
later can tell which skills shaped it. Fill it from what you know, and leave out what you do not:
this pack's version is in its `plugin.json`; where the skills catalog names the Databricks agent
skills and CLI versions (Velox: "Databricks (official) v…", "Databricks CLI in use: v…"), use those;
elsewhere `databricks --version` and `databricks aitools version` say. Never guess a version.

**`pandoc not found`** is a runtime gap, not a failure: the Markdown report and the workbook are
still written. Say so in one line, name the missing runtime, and offer the install once
(`brew install pandoc` · `winget install JohnMacFarlane.Pandoc` · `apt install pandoc`) — never
rewrite the report by hand to compensate, and never present the `.md` as if it were the `.docx`.

The report follows the delivery template — Part A Discovery (1 executive summary, 2 business
context and target-state requirements, 3 data landscape, 4 workload catalogue, 5 dependencies and
lineage), Part B Assessment (6 governance and PII, 7 security posture, 8 technical debt, 9
complexity and scope, 10 target architecture and component mapping, 11 roadmap and cost estimate,
12 risks, assumptions and open decisions; and §8a cost & performance when a `cost-performance` review
ran — computed from the system-table reads Velox saved (or, where billing was refused, Velox's estimate in
`estimate/`, every amount marked estimated, not billed), never written by hand, with each workspace's tags,
owners and cost alerts counted from Velox's `governance.json` (tag keys and whether an owner is recorded, never who;
account budgets are an ask); its findings grouped by FinOps
Framework domain (`finops_domain`: Understand, Quantify Business Value, Optimize, Manage, then "Not classified"), each
with its capability and lever), Appendix (evidence, best-practice references,
stakeholder questionnaire). `references/report-template.md` maps each section to its register.
Workbook tabs in reading order: Summary · Readiness · Decisions · Rationalization · Findings ·
Business Rules · Requirements · Inventory · Open Questions (grouped by person, with an email draft)
· Traceability · Dependencies · Sufficiency · Sources. §1 with §9–§12 is the decision part and must
fit five pages; if not, the assessment is describing, not deciding. Numbers carry locators; no adjective without a number; recommendations are imperative
and owned ("Retire 112 tables — owner: DBA lead, confirm by 10-01").

## Related skills

`discovery-intake`, `requirements-extraction`, `legacy-etl-archaeology` (the registers this reads) ·
Databricks' own skills for the architecture section, when listed — `databricks-unity-catalog`
(topology, tags, masks), `databricks-metric-views` (measures), `databricks-pipelines` /
`databricks-jobs` / `databricks-dabs` (ingestion, orchestration, deployment),
`databricks-serverless-migration` (compute). Name the one you used.

## References

`../discovery-intake/references/run-layout.md` · `references/report-template.md` — section ↔
register map and the `rationalization.jsonl` schema · `scripts/build_deliverables.py --help` ·
`../legacy-etl-archaeology/references/framework-guide.md` — what a framework's flows are.
