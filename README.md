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
