---
name: discovery-intake
description: "LOAD THIS FIRST, before any step, for any discovery, assessment, current-state review, migration or consolidation ask on a Databricks data project — the two assessment levels (code and workspace / code only) are defined here, the level arrives in the brief from the Assess step, and a run that does not follow it is not comparable to any other. Entry point for the pack: classify the project type, inventory the evidence that exists, pin down the decision the assessment must serve, then emit a source request, an evidence-sufficiency gate, and confirmation questions before handing off to requirements extraction, legacy code archaeology, or report synthesis. Triggers include a bare 'assess this project', 'client wants to move to Databricks', '300 stored procs to understand', workspace consolidation, rising Databricks cost. Not for writing pipelines, deploying bundles, or tuning queries."
compatibility: "Runs outside Databricks (Claude Code, Velox or equivalent). Databricks CLI + managed MCP optional. Python 3.9+ and openpyxl for the deliverables generator; pandoc optional for .docx."
metadata:
  version: "0.9.0"
---

# Discovery intake — the entry point for every assessment

Assessments fail one way: someone fills every section of a template and the result describes
everything but **helps nobody decide anything**. Three things were never settled: *what kind of
project this is*, *what evidence exists*, *who decides what with the result*. This skill settles
them, then hands off to `requirements-extraction`, `legacy-etl-archaeology`, `assessment-synthesis`.

No lectures: plain statements of what to ask, what to request, what cannot yet be concluded.
Artifacts in the user's language; identifiers verbatim.

## Three rules, never broken

1. **Do not invent.** No table, column, catalog, job, or system name that evidence has not shown;
   no number without a `locator`. Use `<catalog>.<schema>.<table>`, `<source system>` until
   verified. Invented names look real, get copied into code, and surface in front of the client.
2. **Separate "the source says" from "I infer".** Every current-state statement is `stated`
   (locator), `reproduced` (observed by running it on sample data — the strongest for behaviour),
   or `inferred` (basis given, and an open question raised). Conclusions rest on `stated` or
   `reproduced`.
3. **Deliver while asking.** Each turn: deliver everything that does not depend on an answer,
   then ask **≤ 5 blocking questions**, each with *why · recommended default · what breaks if wrong ·
   who to ask*. Users abandon a skill after the second interrogation.

**First turn on thin input** ("client wants SQL Server → Databricks, I have some procs, where do I
start?"): the deliverable is the proposal, in the reply — the provisional type and input levels, an
Axis C sentence to edit, what to request and why, ≤ 5 questions. Write `intake.md` and the source
request once the user confirms the scope and the Axis C sentence — an agent that runs an agreement
step (Velox does) runs this skill after it. Never answer "give me more information".

**Do not fan out (`propose_agents` / `run_agents`) before this skill is loaded and the level is
chosen.** The parallel scan, when useful, is step one of DELIVER, scoped per the type module, with
each worker writing its findings into `runs/<run>/<worker>.jsonl` under the project (a path the
shell can read back), never into chat or tool-result files (measured 2026-10-07, two runs: a swarm
launched before `load_skill` wrote to a path the sandbox denied reading back, ~7 minutes lost, and
the agent re-read the code itself). Velox files each worker's full output as its own Markdown note
under `.velox/swarm/run-N-<label>/`; read them **one note per Read call**, never `cat` several
together — a tool result over ~25 KB is moved to a file the sandbox will not let you read back
(measured 2026-10-09: a 30 KB `cat` of three notes).

**The approach is decided before the run, on the Assess step — never asked here.** The level the
client agreed to arrives in the brief, in one of two fixed wordings (the person's answer is *how the
assessment reads the estate*, and its wording must not change from run to run — measured
2026-10-05/06: four runs, four different option sets, so no two assessments were comparable):

1. **Code and workspace assessment** — "The client agreed to the code and workspace assessment:
   <ENV> at <host> … connected". Read code + docs + each named workspace: Unity Catalog, system
   tables, security posture scored. Through the Velox app where it is installed, read-only through
   the Databricks CLI elsewhere; never a table's rows. Do not call `request_databricks_workspace`
   for a workspace the brief already names.
2. **Code assessment** — "The client agreed to the code assessment only". Code + docs only:
   registers, findings, readiness; security posture from infrastructure code only, reported as not
   scored. Do not ask for a workspace at any point of the run; note it in `source_request.md` line 1
   as ❌ none yet (OQ-xx), the first open item.

A brief that names neither (a chat started outside the Assess step) is a code assessment; say so in
one line and go on. A third shape is allowed only when the project genuinely has it (e.g. "scanner
output only", when Lakebridge/UCX exports were handed over and there is no code), and it is a note
in the plan, not a question.

**No approach card.** The intake's ≤ 5 blocking questions are their OWN card, asked first — or,
when a default is honest, taken as the default and raised as `OQ-` records with `default` filled,
which is what Rule 3 means by *deliver while asking*. Security from code reads as "from
infrastructure code", not a tool name (Terraform today, bundles or Bicep elsewhere). Reviewed live
2026-10-06: a card that got the two options right still ran 90 words of deliverables and asked three
intake questions in the same box; since velox-spec `databricks-assess-levels` the level comes from
the screen the client signed, and the card is gone.

## Blocked mid-run — offer options, never decide alone

Every skill in this pack works one loop: **propose the plan → the person accepts → run everything
you can with the access you already have → when blocked, hand off with options.** Do not ask before
the first attempt; do not stop at the first refusal either.

Blocked means the next step needs something only the person (or their client) may give: more
access, an input you cannot reach, a cost, or a risk. Then use the session's question tool (Velox:
`ask_user`) — not prose — with:

- **2–4 options**, one marked *recommended*, each saying what it costs the person (a sign-in, a
  message to the client, a file round-trip, a gap left in the report). Always include the
  cheapest honest one — usually "skip, and say so in the report". **A cost line names what the
  PERSON does, in their words** ("you run `databricks auth login …` in your own terminal, then
  confirm here"), never what the agent wishes it could do ("a browser round-trip" — the agent's
  sandbox has no browser).
- **The recommendation from evidence you checked**, not habit (e.g. their login *is* an admin for
  this host). Hide an option that cannot work, and say why.
- **Nothing riskier than the bound identity without the answer** — no other login, no elevated
  grant, no write. A choice the person did not make is not theirs to defend to the client.

After the chosen path runs, **check what it left behind and warn rather than block**: a risk that
remains (a grant not revoked, a source read under someone else's login) becomes a finding with a
locator, and the deliverable is still produced — the reviewer decides. Worked example:
`security-posture` (bound read-only service principal first; under half the catalog readable →
*own login for this step* (in Velox, the workspace connected again from the card as the
person, never another login's `--profile`) · *client grants admin briefly* · *client's admin runs the bundle* ·
*skip*; a grant still in place → a high finding).

**A blocked pack script is a stop, never a rewrite.** When a pack script (any `scripts/*.py` of
this pack — `write_records.py`, `write_manifest.py`, `posture.py`, `build_deliverables.py`) is
refused by the shell guard, blocked, or fails, do not replace it with a script you write "with the
same validation", and do not copy it into the project: the pack's own script IS the control, and a
local copy is a control nobody reviewed (measured 2026-11, VEL-1683: an agent wrote `*_local.py`
writers when the guard refused `write_records.py`, and carried on). Stop that step and hand off as
above — the script's path, the exact message, and what the step would have produced (which
register, which deliverable) — with options such as *you let the shell guard read the pack folder
and I rerun it* (recommended when the message is a guard refusal) · *you run the command yourself
and confirm here* · *skip this step, and the report says what is missing*. **Never download,
unpack or install a runtime or package into the project folder** (measured 2026-11: a 166 MB
`Python/` appeared in a project worktree). A missing interpreter or package is the person's to
install: give the exact command for their OS — Windows `winget install Python.Python.3.12`, macOS
`brew install python`, Linux the distro's package (`sudo apt install python3`); for a package,
`python3 -m pip install <pkg>` (Windows `py -3 -m pip install <pkg>`) — or skip the step.

## Cost discipline

Read `references/run-layout.md` once; load **one** project-type module; do not copy source files
(reference by path + sha256); respect the record budget in run-layout; produce **one** report — the
generator's, built twice: the DRAFT right after the registers, the final from `registers/` when the
person says "regenerate" — and write only the five author sections.

**The reply itself is not a deliverable.** The user is about to open the report and the workbook;
summarising them in chat writes the same content a third time. Keep the turn under ~300 words:
what you concluded, what you wrote (paths), the ≤ 5 blocking questions, and what you deliberately
did not conclude. Findings, rule tables and inventory belong in the registers, where they carry a
locator and can be merged — in chat they are read once and lost.

---

## Step 1 — Three-axis intake → `intake.md`

### Axis 0 — ask the team first

If the session offers a team-knowledge tool (Velox: `ask_team_knowledge`, present only when the
team shares a Knowledge Hub), your first call in the run — before the intake card, before any
file — is ONE question to it: *"What does the team already know about <client / system>: earlier
assessments, decisions made, owners, related tickets, known risks, open questions?"* Three outcomes,
each written as one line under `## Team knowledge` in `intake.md`:

- **It answered** → every statement you keep is L1 evidence, `kind: stated`, `source_id: src-hub-NN`,
  locator = the citation the Hub returned (title · url); prior decisions pre-fill Axis C, prior
  open questions go to `open_questions.jsonl` as `answered` or re-asked, never re-discovered.
- **Nothing on record** → `Team knowledge: none on record (asked <date>)`. Not a finding.
- **Unavailable or an error** → quote its message in that line, do not retry this turn, continue.
  "The Hub has nothing" and "the Hub is down" must stay distinguishable in the report.

No such tool → skip the axis silently. Measured 2026-10-08: without this step the agent consulted
the Hub only when the person typed "knowledge hub", and every run re-derived what the previous one
had already put in front of a reviewer.

### Axis A — project type, via the real driver

Do not ask "what kind of project". Ask: **"Why now? If nothing is done, what happens in 12 months?"**

| Type | Signals | Real driver usually | Module |
|---|---|---|---|
| 1 Migration / modernization | legacy, license ending, Teradata/Oracle/SQL Server/SSIS/Informatica, "move to" | license cost, cannot scale, the one expert is leaving | `project-type-migration.md` |
| 2 Greenfield lakehouse | nothing central, Excel everywhere, "we want a platform" | one stuck use case, or "we need AI" | `project-type-greenfield.md` |
| 3 Platform / consolidation | many workspaces, merger, permissions a mess, hive_metastore | duplicate spend, audit, M&A | `project-type-consolidation.md` |
| 4 Cost & performance | bill rising, jobs overrun, dashboards slow | budget cut, SLA broken, CFO asking | `project-type-cost-performance.md` |
| 5 Real-time / streaming | real-time, Kafka, events, minutes | an operational action — or a wish | `project-type-streaming.md` |
| 6 ML / AI platform | models in notebooks, RAG, agents, GenAI on our data | cannot reach production; leadership pressure | `project-type-ml-ai.md` |
| 7 Data sharing | partners, sell data, Delta Sharing, clean room | contract, partner requirement | `project-type-sharing.md` |

Two types heard → primary by real driver, other `secondary`; load both modules. Stated driver ≠
type → first finding. Unclassifiable after two rounds → `unknown`, run migration module, question #1.

### Axis B — inputs available, **per source system**

| Level | Exists | Can conclude | Cannot — say so |
|---|---|---|---|
| L0 | user's words | provisional type, source request, questions | any number, any quality/complexity judgement |
| L1 | documents, transcripts, tickets, **team knowledge** (the Hub's answer, Axis 0) | `stated` requirements, glossary, goals, prior decisions and owners | the running system — docs describe the design |
| L2 | code / DDL / ETL artifacts / application code (services, APIs, dashboards) | running rules, dependencies, complexity, doc-vs-code conflicts, every place data lives or leaves | volume, usage, data quality |
| L3 | source access or scanner output (Lakebridge Analyzer, catalogs, query logs) | inventory, real usage, orphans, volume | business meaning, keep/drop |
| L4 | Unity Catalog, system tables, workspace | cost baseline, lineage, security posture (`security-posture`; SAT results) | what *should* exist — Axis C |

At L0–L1 every current-state section reads *"no evidence yet — needs [source]"*.

**Name every source system first — `source_systems` is the first register of a run.** One record
per system the code, config and documents reach (`SYS-<n>`: name, engine, host, port, database as
the code names them, a locator each), written through `write_records.py` before any inventory
object, because every `inventory` record names its `system` and the writer refuses one that does
not. A system is NAMED, never signed in to: no user, password, token or DSN in the record or its
excerpts — the writer refuses those by key, and so does Velox's reader. Credentials found in code
are a `findings` record (category `security`, the locator, no excerpt of the value). Velox's Scope
step checks each accepted system against the source afterwards, with the person's own sign-in.

### Axis C — the decision

> "This report is for **[who]** to decide **[what]** before **[when]**."

Go/no-go → feasibility, blockers, prerequisites · Scope → rationalization matrix · Budget → effort
drivers, cost baseline · Architecture → options with prices · Tool → criteria and scores. Missing?
Ask *"after reading it, what will you do differently?"* No action → no assessment yet; say so.

## Step 2 — Source request → `source_request.md`

Load the module; it lists sources in **required / recommended / optional** tiers with *why* and *how
to obtain*. Mark received sources with a locator; for each missing required source, name the
conclusion that will be absent. Two universals: **scanner output beats human documents** (tools
describe the running system; documents describe a design), and **request access on day one** —
the longest lead item.

"Request access" is an ACTION, not a line in a table — except for the workspace, which the level
decides: on a code assessment do not ask for one (line 1 of `source_request.md` reads ❌ none yet,
OQ-xx); on a code and workspace assessment the brief names it (✅ connected as the signed-in person).
Only a chat started outside the Assess step, with no level in its brief, asks through the session's
tool (Velox: `request_databricks_workspace` — the card lets the person connect one or say they have
none yet), and records the outcome on that same line.
Measured 2026-10-05: two full assessments of the same project — one with a saved workspace one
click away — never asked, and both ended with "security: not scored, needs a workspace".

Both this file and `sufficiency.md` are read by a reviewer who is not a data engineer and are
copied to the client: write their cells as `run-layout.md` › *Words a reviewer reads* says, and
give every source a short **Ask for**.

## Step 3 — Evidence-sufficiency gate → `sufficiency.md`

| Conclusion (from Axis C) | Evidence required | In hand (locator) | State |
|---|---|---|---|
| "230 of 340 tables migrate" | inventory + usage ≥ 90 days incl. month-end | analyzer ✅ · usage ❌ | ❌ |
| "effort ≈ N" | complexity + trial transpile rate | complexity ✅ · trial ❌ | ⚠️ range only |

❌ → the report section is one sentence: *insufficient evidence; needs X; risk if skipped Y*.
⚠️ → a range or a condition, never a point value. Always include the **usage window row** (source,
start, end, last restart if DMV-based). The table goes in the report appendix — it is what makes
the client trust the rest. Agents fill gaps with plausible prose; this table forces gaps to show.

## Step 4 — Confirmation questions → `open_questions.jsonl`

Generated from contradictions and gaps, never from a template. Weak: "how does revenue work?"
Strong: "`sp_Calc_Daily_Revenue:45-52` excludes `HCM-99` and `status = 9`; spec §4.1 mentions
neither. Still valid, and who decides?" Fields: `question · why · evidence · ask (a person) ·
default · impact_if_wrong · blocking`. ≤ 5 to the user per turn, ordered by `impact_if_wrong`.

## Step 5 — Hand-off

| In hand | Hand to | Returns |
|---|---|---|
| documents, transcripts (L1) | `requirements-extraction` | `requirements`, `findings`, `open_questions` |
| procs, SSIS, SQL, schedulers (L2) | `legacy-etl-archaeology` | `business_rules`, `inventory`, `dependency_edges`, `findings` |
| application code — services, buses, APIs, dashboards (L2) | `legacy-etl-archaeology` with `references/app-estate-guide.md` — the data-surface inventory and the serving layer are in scope | `inventory` (every store, endpoint and view), `business_rules`, `findings` |
| scanner output (L3–L4) | the type module says how to read it | `inventory`, `findings` |
| a connected workspace (L4) | `databricks-unity-catalog` (catalog, lineage, system tables) and `databricks-dbsql` (queries) — Databricks' own agent skills, when listed; otherwise read `system.*` and `information_schema` directly, read-only | `inventory`, `findings` |
| registers pass the gate | `assessment-synthesis` | `rationalization`, workbook, report |

After each return, update `sufficiency.md` and the question list. Discovery is a loop.

**Every run ends with the DRAFT, gate passed or not.** Write `assessment/<project>/author-sections.md`
with all five sections — `## decision` first (the sentence from Axis C and what the evidence lets
you recommend so far), then `## architecture`, `## roadmap`, `## drivers` and `## risks`
(`assessment-synthesis` §2–§5). A section whose input is not agreed yet still gets written: it opens
with "Not agreed yet:" and names what it needs (the question, the person) — the final build
refuses a section that still opens that way. Then build the report with `assessment-synthesis`'s generator and
`--include-unreviewed`. A gate that has not passed is what the decision section says is still
missing; it is never a reason to skip the draft. Measured 2026-11-12: a run that read the gate as
"not yet" wrote no author sections, so the Velox Assess step's summary — which reads `## decision`
and `## risks` from that file — showed "The run wrote no decision section" over a run that had
asked for and recorded its decision.

**What the next run inherits.** The reviewed registers stay in the project (`registers/`), and in
Velox the session's lesson — what was tried, decided and left open — is drafted by session memory
when the session ends and shared to the team's Knowledge Hub once its owner approves it. Say so in
the hand-off line of the final message ("approve the lesson draft in Settings → Knowledge so the
next assessment starts from this one"); do not write a lesson by hand — the draft is the app's.

## Writing records

**Every record a person reviews explains itself** — `meaning`, `impact`, `risk` and a `recommendation`
(`accept` / `reject` / `defer`, a reason, confidence `high` / `medium` / `low`) are fields of the record
(`run-layout.md` › "Every reviewed record explains itself"), written with the record, in the client's
business words. The card, the chat and the report show exactly these; nothing you say in the chat
about a record replaces them. Recommend `defer` when the client must answer first and name the OQ.

Records reach a register through ONE door: `python3 "<directory>/scripts/write_records.py"
<run dir> <register> <records.json | ->` — a JSON array in, validated JSON Lines out, upserted by
id (edges by `from|to|kind`). It refuses a record with the wrong id prefix, no evidence, an
evidence entry without a locator, or text over budget, and then writes nothing. Draft the array in
a file under `runs/<run>/tools/` or pipe it on stdin — a draft under `tools/` is deleted once
its records are in the register (a second copy beside the register goes stale the moment a reviewer
edits one), so to change a record later, draft it again; never write JSONL by hand and never keep the
records inside a Python script that prints them (measured 2026-10-08: 27 KB of records lived in
`build_run01_registers.py`, where no reviewer would look).

The manifest has its door too: `python3 "<directory>/scripts/write_manifest.py" <run dir>
<fields.json | ->` — `sources` as `{source id: [paths relative to the project root]}` (it hashes
every file under them), `executions` as the full list (each `log` must exist), plus `skill`,
`model`, `sources_requested_not_available`, `notes`. It takes `run_id`, `project` and `counts` from
the run folder and keeps what pack scripts added (posture.py's `external_access`). Run it last,
after the records; never write a manifest builder of your own (measured 2026-10-09: one per run).

## Layout, review, and client-data constraints

`assessment/<project>/` per `references/run-layout.md`. The agent writes only into `runs/<run>/`;
a human reviews in Velox — the Assessment session's **Assess** step, or the **Discovery** section in a chat (or `review.md` by hand) — and the decisions land in
`registers/`. Deliverables (`discovery-<project>.xlsx`, `assessment-report.md/.docx`) are generated
next to the project dir and are what people open — first as a labelled DRAFT from the run, then
regenerated from `registers/` when the person says "regenerate" (`assessment-synthesis` §6).

Touching client data: **read-only**; service principal + OAuth M2M, no personal PATs; egress is
metadata, statistics, and ≤ 20 masked sample rows; every access recorded in `manifest.json`.

## Related skills and boundaries

Not here: detailed extraction (`requirements-extraction`), code reading (`legacy-etl-archaeology`),
matrix and report (`assessment-synthesis`), code conversion (Lakebridge), security posture
(`security-posture` — SAT's checklist, read-only, or SAT's own results), pipeline design (Databricks' own agent skills when listed — `databricks-pipelines`,
`databricks-jobs`, `databricks-dabs`, `databricks-serverless-migration`), pricing (delivery lead).
Build on those skills by name and say which one you used; this pack covers what they do not —
evidence before the lakehouse exists, traceable registers, the client-facing report.

## References

`references/run-layout.md` (required) · `references/project-type-*.md` (one, per Axis A) ·
`references/databricks-builtin-map.md` (before building anything Databricks may already ship).
