# velox-skills

Claude Code plugin marketplace maintained by Velox.

## Install

```
/plugin marketplace add kms-healthcare/velox-skills
/plugin install databricks-discovery
```

Update later with `/plugin marketplace update velox-skills`.

## Plugins

### `databricks-discovery`

A skill pack that covers the **discovery & assessment** phase of a data project on Databricks,
written for engineers who also own requirements. Databricks ships 29 official agent skills — all
for implementation; none for discovery, assessment, or requirements. This pack fills that gap by
encoding the methodology Databricks and its partners already publish (five-phase migration,
Lakebridge, SAT, UCX, Well-Architected Framework) into agent behaviour.

| Skill | Role |
|---|---|
| `discovery-intake` | Mandatory entry point. Three-axis intake (project type via the real driver · inputs available · decision to serve), source request per project type, evidence-sufficiency gate, blocking questions, hand-off. Seven project-type modules: migration, greenfield, consolidation, cost & performance, streaming, ML/AI, data sharing. |
| `requirements-extraction` | Documents, transcripts, tickets → `requirements.jsonl` with locators, stated-vs-inferred, conflicts, open questions. |
| `legacy-etl-archaeology` | Stored procedures, SSIS/Informatica, Synapse pipelines and notebooks, Azure ML workspaces, schedulers, SSRS → business-rule register (VERIFIED / CONFLICT / CODE-ONLY / CONFIG-ONLY / DEAD), dependency graph, inventory with real usage. A metadata-driven framework (one generic runner, one flow per config entry or control-table row) becomes one pipeline record per flow, counted by `scripts/expand_flows.py`. Works alongside Lakebridge Analyzer and the `legacy-spec-extraction` skill. |
| `security-posture` | SAT's check catalog (65 checks) evaluated read-only: live workspace through the Databricks CLI (GET only), SAT's own results when the client runs SAT, or Terraform / bundle / grant SQL before a workspace exists. Every check passes, fails, or is reported not assessed with the reason; the 1–5 score is computed by `scripts/posture.py`. Never installs SAT. |
| `cost-performance` | A cost review from the system-table reads Velox saves in the project (billing, jobs and query history, as aggregates, at list price; or Velox's estimate where billing was refused, marked so; tags, owners and cost alerts from `governance.json`): `cost` and `performance` findings, each with its saving, its trade-off, the saved file it rests on and its FinOps Framework place (`finops_domain`, `finops_capability`, `lever`); an open question for every view that could not be read. Files only — never queries the workspace. |
| `assessment-synthesis` | Registers → rationalization matrix (migrate / modernize / retire / defer; convert / rewrite / keep / retire for workloads, a framework's flows decided per runner), waves and pilot, estimate drivers, target-architecture outline. The client deliverables — an Excel workbook plus the assessment report in Markdown and `.docx` — are generated from the registers by `scripts/build_deliverables.py`; only five prose sections are hand-written (decision, architecture, roadmap, drivers, risks), and the final build refuses to ship without them. |

Design principles the pack enforces: never invent object names or numbers; every statement carries
a locator and a `stated`/`inferred` label; the agent proposes into `runs/` and a human merges into
`registers/`; when blocked, the agent hands off with options (one recommended) instead of deciding alone, and warns rather than blocks; deliver what is possible while asking at most five blocking questions per turn; the
report is a decision instrument with an evidence-sufficiency appendix.

Output is budgeted, because an assessment that describes everything decides nothing. Evidence
excerpts, finding details and requirement statements have character limits; the four hand-written
report sections have word budgets the generator warns about; the chat reply is capped because the
report and the workbook are the deliverables. Exactly one report is produced, and it is generated.

Skills are written in English. Artifacts are produced in the user's working language.

### `test-generation-checkpoint`

One skill, `velox-test-generation-checkpoint`, for the test cases Velox's built-in `test-generation`
skill writes. Right after `cases.md` is written, it gives the tag that says whether a person must
look at the cases before they are relied on, and who: a hard trigger (`po-adjustment`,
`risk-escalation`, `blocked-access`), else a 0–100 `tgq_score` banded into `test-gen-ready`,
`tester-review` or `test-gen-rework`. It records the tag in `checkpoint.md`, puts it on the Cases
review card, and lets an unattended run apply only on `test-gen-ready`. Every threshold is a
setting a rule changes, item by item.

It is skill text only. The agent classifies by reading: what a case does decides what it is, not
its title, a tag or a keyword, so the cases, the ticket and the code may be in any language and a
team's own format. A criterion scores by the share of its items that pass (2 of 3 criteria covered
is 26 of the 40 coverage points), and its line in the record gives that count and names the cases
that earn or lose it, so a reviewer can check the tag from `checkpoint.md` alone.

Two of the four lines are readings, not counts (`one reading`, `negative cases`), and the agent
that wrote the cases reads its own work generously. So, unless a hard trigger has already decided
the tag, an independent reader scores them: one claim per item, each given to a fresh agent whose
job is to refute it (Velox's `verify_claims`, the check `test-generation` already runs on its
Update and Delete rows). It needs Agent Swarm on (Ask or Auto): on Ask, a chat that has approved
no swarm yet shows one card for it. Where no reader runs and no hard trigger fired (Swarm is
Never, the member chose to go solo, nobody attends the run), the record says
`not independently checked` and the tag is `tester-review` at best, so with the defaults a run
nobody attends does not apply. A team that accepts a score no second reader checked says so in
its rule ("checkpoint: a score no second reader checked may be test-gen-ready").

To use it in Velox, an admin does two things on the control plane:

1. Publishes the skills repo: `https://github.com/kms-healthcare/velox-skills.git`, ref `main`,
   folder `test-generation-checkpoint`.
2. Adds a team rule, tagged **Chat** (no app tag, so it is in the prompt before `cases.md` is
   written), with Enforce on so a member's own rule cannot skip it:

   ```
   When you run the `test-generation` skill, load the `velox-test-generation-checkpoint` skill
   (`load_skill`) with it, and follow it on every version of `cases.md`, right after the file is
   written: in every run, also when the member asks for the files only, or no review or apply
   follows. Its checkpoint line (`Checkpoint: <tag> (<score>/100)`) is on the Cases review card and
   is the first line of the reply that shares `cases.md`.

   In a run nobody attends (a schedule), apply only when the checkpoint's tag is `test-gen-ready`;
   with any other tag, `cases.md` is the result and the report names the tag and who acts. This
   rule never allows an apply by itself: an unattended apply still needs a rule that says the run
   may apply.

   If that skill cannot be loaded, say so on the Cases review card (in an unattended run, in the
   report) and do not apply unattended.
   ```

Velox loads a team's published skills only where the team's policy allows imported apps.
`velox run chat` loads a team's skills but not its rules: a command-line run works the checkpoint
only when its prompt names the skill.

## Repository layout

```
velox-skills/
├── .claude-plugin/marketplace.json
└── databricks-discovery/
    ├── .claude-plugin/plugin.json
    ├── skills/<skill>/SKILL.md (+ references/, scripts/)
    └── evals/
        ├── evals.json                    # test prompts + assertions
        ├── trigger/                      # queries for description-triggering evals
        └── fixtures/minhphat-migration/  # synthetic legacy SQL Server DW with graded traps
```
