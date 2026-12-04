"""python3 test_build.py — offline check of build_deliverables.py: DRAFT banner only with --include-unreviewed,
open-question counting (reviewed = still open; answered / rejected = closed), the report still written
without openpyxl (only the .xlsx skipped), and the cost section a cost review adds (velox-spec databricks-cost-review)."""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
EV = [{"source_id": "src-1", "locator": "a.sql:1", "kind": "stated"}]


def rec(i, status, **kw):
    return {"id": f"X-{i}", "title": f"t{i}", "name": f"t{i}", "evidence": EV, "status": status, **kw}


def write(p, recs):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r) + "\n" for r in recs))


def project(tmp):
    root = tmp / "assessment" / "proj"
    reg, run = root / "registers", root / "runs" / "2026-10-07_run-01"
    # every register, one record per status the Review tab writes
    for name in ("requirements", "findings", "inventory", "business_rules"):
        write(reg / f"{name}.jsonl", [rec(f"{name}-{s}", s, severity="high", category="logic", kind="table")
                                      for s in ("reviewed", "confirmed", "deferred", "rejected")])
        write(run / f"{name}.jsonl", [rec(f"{name}-extracted", "extracted", severity="high", category="logic", kind="table")])
    write(reg / "findings.jsonl", [rec(f"findings-none-{s}", "confirmed", severity=s, category="logic", migration_disposition="none")
                                   for s in ("high", "low")])
    write(reg / "rationalization.jsonl", [{"object_id": "obj-1", "name": "T", "kind": "table", "disposition": "migrate",
                                           "evidence": EV, "status": "reviewed"}])
    write(reg / "readiness.jsonl", [{"id": "RDY-data", "dimension": "data", "score": 3, "basis": "code",
                                     "rationale": "r", "evidence": EV, "status": "reviewed"}])
    q = lambda i, st, ans=None: {"id": f"OQ-{i}", "question": f"q{i}?", "why": "w", "ask": "Owner (name: ?)", "default": "d",
                                "impact_if_wrong": "high", "blocking": [], "evidence": EV, "status": st, "answer": ans}
    write(reg / "open_questions.jsonl", [q(1, "open"), q(2, "reviewed"), q(3, "answered", "yes"), q(4, "rejected")])
    write(run / "open_questions.jsonl", [q(5, "extracted")])
    (root / "intake.md").write_text("# Intake\n> This report is for X to decide Y.\n")
    (root / "sufficiency.md").write_text("| a |\n")
    return root


SECTIONS = ("decision", "architecture", "roadmap", "drivers", "risks")


def author_file(root, keys=SECTIONS):
    p = root / "author-sections.md"
    p.write_text("".join(f"## {k}\n\nThe {k}.\n\n" for k in keys))
    return p


def build(root, *flags, out_name=None, env=None):
    out = root.parent / (out_name or "out-" + ("draft" if "--include-unreviewed" in flags else "final"))
    # A final build needs all five author sections (VEL-1834): give it them unless the test brings its own.
    if "--author-sections" not in flags:
        flags = (*flags, "--author-sections", str(author_file(root)))
    r = subprocess.run([sys.executable, str(HERE / "build_deliverables.py"), str(root), "--out-dir", str(out),
                        "--no-docx", *flags], check=True, capture_output=True, text=True, env=env)
    build.stdout, build.out = r.stdout, out
    return (out / "assessment-report.md").read_text()


def open_ids(md):
    sec = md.split("## C. Stakeholder questionnaire")[1]
    return set(re.findall(r"- (OQ-\d+):", sec))


with tempfile.TemporaryDirectory() as d:
    root = project(Path(d))
    draft, final = build(root, "--include-unreviewed"), build(root)

    assert "— DRAFT, unreviewed" in draft.splitlines()[0], draft.splitlines()[0]
    # 4 registers × 1 extracted record + 1 extracted question
    assert "Draft built from 5 unreviewed records" in draft, draft[:400]
    assert "DRAFT" not in final and "Draft built" not in final

    assert open_ids(final) == {"OQ-1", "OQ-2"}, open_ids(final)          # reviewed stays open; answered/rejected closed
    assert open_ids(draft) == {"OQ-1", "OQ-2", "OQ-5"}, open_ids(draft)
    assert "OQ-4" not in final and "OQ-3" not in open_ids(final)
    assert "X-findings-extracted" in draft and "X-findings-extracted" not in final
    assert "X-findings-rejected" not in draft
    assert "X-findings-none-low" not in final and "none 2" in final                  # changes nothing in the migration: counted, not listed
    assert "X-findings-none-high" in final                                           # ...but a high finding is never hidden
    assert (build.out / "discovery-proj.xlsx").exists(), "openpyxl present → the workbook is written"

    # openpyxl not importable (a shadowing module on PYTHONPATH): report written, .xlsx skipped, exit 0
    shim = Path(d) / "no-openpyxl"
    shim.mkdir()
    (shim / "openpyxl.py").write_text("raise ImportError('openpyxl blocked by test_build')\n")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(shim), os.environ.get("PYTHONPATH")]))}
    no_xlsx = build(root, out_name="out-no-openpyxl", env=env)
    assert "## C. Stakeholder questionnaire" in no_xlsx
    assert not list(build.out.glob("*.xlsx")), list(build.out.glob("*.xlsx"))
    assert "workbook (.xlsx) skipped" in build.stdout and "pip install openpyxl" in build.stdout, build.stdout

# ---------- the cost section (velox-spec databricks-cost-review) ----------
def cost_project(tmp):
    root = tmp / "assessment" / "tetra"
    reg, run = root / "registers", root / "runs" / "2026-11-05_run-02-hieunle"
    dev = root / "system-tables" / "2026-11-05" / "dev"
    dev.mkdir(parents=True)
    common = {"since": "2026-10-06", "until": "2026-11-05", "workspace_id": "1", "source": "fact", "price": "list", "currency": "USD"}
    views = {
        "cost_by_day": [{"usage_date": "2026-11-01", "product": "JOBS", "usage_unit": "DBU", "quantity": 100.0, "dbu": 100.0, "list_cost": 30.0},
                        {"usage_date": "2026-11-02", "product": "SQL", "usage_unit": "DBU", "quantity": 20.5, "dbu": 20.5, "list_cost": 14.35}],
        "cost_by_job": [{"job_id": "101", "usage_unit": "DBU", "quantity": 90.0, "dbu": 90.0, "list_cost": 27.0}],
        "cost_by_warehouse": [{"warehouse_id": "8d17", "usage_unit": "DBU", "quantity": 20.5, "dbu": 20.5, "list_cost": 14.35}],
        "jobs": [{"job_id": "101", "name": "nightly_orders", "runs": 30, "dbu": 90.0, "list_cost": 27.0, "code": None, "note": None}],
    }
    for v, rows in views.items():
        (dev / f"{v}.json").write_text(json.dumps({"view": v, "rows": rows, **common}))
    (dev / "queries_by_warehouse.json").write_text(json.dumps({"view": "queries_by_warehouse",
        "refused": "Velox cannot read system.query.history: an account admin enables system.query if it is not enabled."}))
    staging = root / "system-tables" / "2026-11-05" / "staging"
    staging.mkdir()
    for v in ("cost_by_day", "jobs"):
        (staging / f"{v}.json").write_text(json.dumps({"view": v, "refused": "Velox cannot read system.billing.usage: grant it."}))
    run.mkdir(parents=True)
    # Velox's own list of what it could not measure; the agent's cost_scope.json names a workspace never reviewed.
    (root / "system-tables" / "2026-11-05" / "not_measured.json").write_text(
        json.dumps({"not_measured": [{"workspace": "PROD", "reason": "Velox not installed"}]}))
    (run / "cost_scope.json").write_text(json.dumps({"not_measured": [{"workspace": "QA", "reason": "made up by the agent"}]}))
    cev = [{"source_id": "src-st", "locator": "assessment/tetra/system-tables/2026-11-05/dev/jobs.json:4", "kind": "stated"}]
    f = lambda i, sev, disp, cat="cost": {"id": f"FND-COST-{i}", "title": f"cost {i}", "severity": sev, "category": cat,
                                          "migration_disposition": disp, "evidence": cev, "status": "confirmed",
                                          "saving": {"amount": 43, "currency": "USD", "per": "day"}}
    text_saving = {**f("text-saving", "high", None), "saving": {"amount": "43", "currency": "USD", "per": "day"},
                   "finops_domain": "optimise"}                                 # outside the four: not classified
    idle = {"finops_domain": "optimize", "finops_capability": "Workload Optimization", "lever": "usage"}
    trend = {"finops_domain": "understand", "finops_capability": "Reporting & Analytics", "lever": None}
    write(reg / "findings.jsonl", [{**f("high-none", "high", "none"), **idle}, f("low-none", "low", "none"), f("medium", "medium", None),
                                   {**f("perf", "low", None, "performance"), **trend}, text_saving])
    (root / "intake.md").write_text("# Intake\n")
    return root


with tempfile.TemporaryDirectory() as d:
    root = cost_project(Path(d))
    md = build(root)
    sec = md.split("## 8a. Cost & performance")[1].split("\n## 9.")[0]
    # The report's cost section says what it rests on: DEV, the 30 days, DBU and cost at list price, top jobs and warehouses.
    assert "**DEV** — 2026-10-06 to 2026-11-05: 120.5 DBU, 44.35 USD at list price, not the client's rates" in sec, sec
    assert "nightly_orders" in sec and "8d17" in sec, sec
    assert "DEV's queries_by_warehouse was not read: Velox cannot read system.query.history" in sec, sec
    # A workspace not measured is named: one the run says had no Velox, one whose app refused every view.
    assert "PROD: not measured: Velox not installed." in sec, sec
    assert "STAGING: not measured: Velox cannot read system.billing.usage: grant it." in sec, sec
    assert "QA" not in sec, sec                                                      # the agent's file is not read when Velox saved its own
    # Only findings that change a decision: a low `none` stays in the workbook, a high `none` stays in the report.
    assert "FND-COST-high-none" in sec and "FND-COST-medium" in sec and "FND-COST-perf" in sec, sec
    assert "FND-COST-low-none" not in md
    assert "about 43 USD a day, at list price, an estimate" in sec, sec
    # A saving written as text ("43") is not formatted, and does not cost the rest of the report.
    row = next(l for l in sec.splitlines() if "FND-COST-text-saving" in l)
    assert "about" not in row, row
    # Grouped by FinOps domain in the Framework's order, with the capability and lever; the rest last, not dropped.
    heads = [l.strip("*") for l in sec.splitlines() if l in ("**Understand Usage & Cost**", "**Quantify Business Value**",
             "**Optimize Usage & Cost**", "**Manage the FinOps Practice**", "**Not classified**")]
    assert heads == ["Understand Usage & Cost", "Optimize Usage & Cost", "Not classified"], heads
    group = lambda h: sec.split(f"**{h}**")[1].split("\n**")[0]
    assert "FND-COST-perf" in group("Understand Usage & Cost") and "Reporting & Analytics" in group("Understand Usage & Cost")
    row = next(l for l in group("Optimize Usage & Cost").splitlines() if "FND-COST-high-none" in l)
    assert "| Workload Optimization | usage |" in row, row
    assert "FND-COST-medium" in group("Not classified") and "FND-COST-text-saving" in group("Not classified"), sec
    # Not listed twice: cost findings leave the debt table when the cost section carries them.
    debt = md.split("## 8. Technical debt register")[1].split("## 8a.")[0]
    assert "FND-COST-medium" not in debt, debt
    from openpyxl import load_workbook
    wb = load_workbook(root.parent / "out-final" / "discovery-tetra.xlsx")
    assert any(c.value == "FND-COST-low-none" for row in wb["Findings"].iter_rows() for c in row), "kept in the workbook"

with tempfile.TemporaryDirectory() as d:
    # Reads saved before the desktop wrote not_measured.json: the run's cost_scope.json still names what was not measured.
    root = cost_project(Path(d))
    (root / "system-tables" / "2026-11-05" / "not_measured.json").unlink()
    sec = build(root).split("## 8a. Cost & performance")[1].split("\n## 9.")[0]
    assert "QA: not measured: made up by the agent." in sec and "PROD: not measured" not in sec, sec

def estimate_files(root):
    """The desktop's estimate for STAGING, whose billing was refused: the views it builds, in estimate/."""
    est = root / "system-tables" / "2026-11-05" / "staging" / "estimate"
    est.mkdir()
    common = {"since": "2026-10-06", "until": "2026-11-05", "workspace_id": None, "source": "estimate", "price": "estimate",
              "currency": "USD", "notes": ["Estimated, not billed: each SQL warehouse is taken as up from each query to its end "
                                           "plus its auto-stop."]}
    (est / "cost_by_day.json").write_text(json.dumps({"view": "cost_by_day", **common, "rows": [
        {"usage_date": "2026-11-01", "product": "SQL", "usage_unit": "DBU", "quantity": 12.0, "dbu": 12.0, "list_cost": 10.92}]}))
    (est / "jobs.json").write_text(json.dumps({"view": "jobs", **common, "price": None, "currency": None, "notes": [], "rows": [
        {"job_id": "202", "name": "bulk_reload", "runs": 2, "run_seconds": 21240, "dbu": None, "list_cost": None}]}))
    return est


with tempfile.TemporaryDirectory() as d:
    # Billing refused, estimated instead: the section shows the estimate, never as billed, and cites the estimate's file.
    root = cost_project(Path(d))
    estimate_files(root)
    sec = build(root).split("## 8a. Cost & performance")[1].split("\n## 9.")[0]
    assert ("**STAGING** — 2026-10-06 to 2026-11-05: 12.0 DBU, 10.92 USD ESTIMATED by Velox from SQL warehouse up-time, "
            "not billed: billing could not be read [system-tables/2026-11-05/staging/estimate/cost_by_day.json]") in sec, sec
    assert "> Estimated, not billed:" in sec, sec
    assert "bulk_reload" in sec and "system-tables/2026-11-05/staging/estimate/jobs.json" in sec, sec
    assert "| Estimated cost |" in sec, sec
    assert "STAGING's cost_by_day was not read (estimated instead): Velox cannot read system.billing.usage" in sec, sec
    assert "STAGING: not measured" not in sec, sec
    # DEV's billed figures keep their own wording and files.
    assert "**DEV** — 2026-10-06 to 2026-11-05: 120.5 DBU, 44.35 USD at list price, not the client's rates" in sec, sec

with tempfile.TemporaryDirectory() as d:
    # An estimate that could not be built: the workspace stays not measured, and why there is no estimate is said.
    root = cost_project(Path(d))
    est = root / "system-tables" / "2026-11-05" / "staging" / "estimate"
    est.mkdir()
    (est / "failed.json").write_text(json.dumps({"reason": "The workspace did not list its query history (HTTP 403)."}))
    sec = build(root).split("## 8a. Cost & performance")[1].split("\n## 9.")[0]
    assert ("STAGING: not measured: Velox cannot read system.billing.usage: grant it. No estimate either: "
            "The workspace did not list its query history (HTTP 403).") in sec, sec

with tempfile.TemporaryDirectory() as d:
    # Tags, owners and alerts: counts and tag keys from Velox's governance.json, never who owns what; a failed read says
    # why; account budgets are always an ask.
    root = cost_project(Path(d))
    day = root / "system-tables" / "2026-11-05"
    (day / "dev" / "governance.json").write_text(json.dumps({"source": "workspace", "truncated": False, "unread": [
        {"what": "clusters", "reason": "The workspace did not list its clusters (HTTP 403)."}],
        "resources": [{"kind": "warehouse", "id": "8d17", "name": "bi", "tag_keys": ["team"], "owner": True},
                      {"kind": "job", "id": "101", "name": "nightly_orders", "tag_keys": [], "owner": True}],
        "alerts": {"total": 2, "cost": ["Daily DBU spend"]}}))
    (day / "staging" / "governance.json").write_text(json.dumps({"source": "workspace", "failed": "HTTP 401."}))
    sec = build(root).split("## 8a. Cost & performance")[1].split("\n## 9.")[0]
    assert ("| DEV | 1 warehouse, 1 job | 1 of 2 | 2 of 2 | team | Daily DBU spend | "
            "system-tables/2026-11-05/dev/governance.json |") in sec, sec
    assert "DEV: untagged: job nightly_orders." in sec, sec
    assert "DEV: clusters not listed: The workspace did not list its clusters (HTTP 403)." in sec, sec
    assert "STAGING: tags, owners and alerts not read: HTTP 401. [system-tables/2026-11-05/staging/governance.json]" in sec, sec
    assert "ask the account admin" in sec, sec

with tempfile.TemporaryDirectory() as d:
    # A review saved before governance.json: no tags part at all.
    assert "Tags, owners and alerts" not in build(cost_project(Path(d)))

with tempfile.TemporaryDirectory() as d:
    # No cost review: no cost section.
    assert "## 8a." not in build(project(Path(d)))

# ---------- frameworks (VEL-1723): workload dispositions are decisions; a framework is one row in the report ----------
sys.path.insert(0, str(HERE.parents[1] / "discovery-intake" / "scripts"))
import build_deliverables as bd  # noqa: E402
import theme  # noqa: E402
import write_records  # noqa: E402
assert {k: list(v) for k, v in write_records.DISPOSITIONS.items()} == bd.LAYER_DISPOSITIONS   # keep the two in step


def framework_project(tmp):
    root = tmp / "assessment" / "flows"
    reg = root / "registers"
    flows = range(45)
    write(reg / "inventory.jsonl",
          [{"id": "obj-1", "kind": "notebook", "name": "nb_ingest", "evidence": EV, "status": "reviewed"},
           {"id": "obj-2", "kind": "procedure", "name": "sp_load", "evidence": EV, "status": "reviewed"}]
          + [{"id": f"obj-1-f{i}", "kind": "pipeline", "name": f"f{i}", "runner": "obj-1", "schedule": "daily",
              "enabled": i != 0, "evidence": EV, "status": "reviewed"} for i in flows])
    write(reg / "rationalization.jsonl",
          [{"object_id": "obj-1", "kind": "notebook", "name": "nb_ingest", "disposition": "convert",
            "target_component": "generic Databricks runner", "status": "reviewed"},
           {"object_id": "obj-2", "kind": "procedure", "name": "sp_load", "disposition": "rewrite",
            "target_component": "<catalog>.silver.x", "status": "reviewed"}]
          + [{"object_id": f"obj-1-f{i}", "kind": "pipeline", "name": f"f{i}", "runner": "obj-1",
              "disposition": "retire" if i == 0 else "rewrite" if i == 1 else "convert",
              "target_component": None if i == 0 else f"generic Databricks runner — entry f{i}", "status": "reviewed"} for i in flows])
    (root / "intake.md").write_text("# Intake\n")
    return root


with tempfile.TemporaryDirectory() as d:
    root = framework_project(Path(d))
    md = build(root)
    s4 = md.split("## 4. Workload catalogue")[1].split("\n## 5.")[0]
    assert "47 workloads (45 of them flows of 1 framework)" in s4, s4[:300]
    assert "nb_ingest — 45 flows (1 disabled)" in s4 and "| f7 |" not in s4, s4
    s9 = md.split("## 9. Migration complexity & scope")[1].split("\n## 10.")[0]
    assert "**47 of 47 objects decided (100%)" in s9, s9[:300]                       # convert / rewrite / retire are decisions
    assert "| Kind | retire | convert | rewrite | undecided |" in s9 and "| pipeline | 1 | 43 | 1 | 0 |" in s9, s9
    assert "nb_ingest — 45 flows" in s9 and "retire 1 · convert 43 · rewrite 1" in s9 and "| f7 |" not in s9, s9
    s10 = md.split("## 10. Target architecture & component mapping")[1].split("\n## 11.")[0]
    assert "nb_ingest — 45 flows" in s10 and "entry f7" not in s10 and "<catalog>.silver.x" in s10, s10
    from openpyxl import load_workbook
    wb = load_workbook(root.parent / "out-final" / "discovery-flows.xlsx")
    hdr = [c.value for c in next(wb["Inventory"].iter_rows(max_row=1))]
    assert hdr[2:4] == [theme.header_label("name"), theme.header_label("runner")], hdr
    assert sum(1 for r in wb["Rationalization"].iter_rows(min_row=2) if r[0].value) == 47        # one row per flow
    summary = {r[0].value: r[1].value for r in wb["Summary"].iter_rows() if r[0].value}
    assert (summary.get("convert"), summary.get("rewrite"), summary.get("undecided")) == (44, 2, 0), summary

# ---------- a framework's row gives each schedule its flows run on (review of #17, VEL-1722's estate) ----------
with tempfile.TemporaryDirectory() as d:
    root = Path(d) / "assessment" / "sched"
    reg = root / "registers"
    hourly = "hourly (trigger TR_Hourly)"
    write(reg / "inventory.jsonl",
          [{"id": "obj-1", "kind": "notebook", "name": "nb_ingest_entity", "evidence": EV, "status": "reviewed"}]
          + [{"id": f"obj-1-f{i}", "kind": "pipeline", "name": f"f{i}", "runner": "obj-1", "schedule": hourly if i < 3 else None,
              "enabled": True, "evidence": EV, "status": "reviewed"} for i in range(6)])
    write(reg / "rationalization.jsonl",
          [{"object_id": "obj-1", "kind": "notebook", "name": "nb_ingest_entity", "disposition": "retire",
            "target_component": "stays in the source until the last rewrite is live", "status": "reviewed"}]
          + [{"object_id": f"obj-1-f{i}", "kind": "pipeline", "name": f"f{i}", "runner": "obj-1", "disposition": "rewrite",
              "target_component": f"<catalog>.bronze.f{i} (native ingestion)", "status": "reviewed"} for i in range(6)])
    (root / "intake.md").write_text("# Intake\n")
    md = build(root)
    s4 = md.split("## 4. Workload catalogue")[1].split("\n## 5.")[0]
    row = next(line for line in s4.splitlines() if "nb_ingest_entity — 6 flows" in line)
    assert f"| {hourly} (3), none (3) |" in row, row                    # never the hourly schedule alone
    s10 = md.split("## 10. Target architecture & component mapping")[1].split("\n## 11.")[0]
    assert "stays in the source until the last rewrite is live" in s10, s10   # the runner's condition reaches the report

# ---------- every data-layer kind is a store, never a workload (evals 6 and 7: lake folders read as workloads) ----------
assert set(write_records.KINDS["data"]) <= bd.STORE_KINDS, set(write_records.KINDS["data"]) - bd.STORE_KINDS
with tempfile.TemporaryDirectory() as d:
    root = Path(d) / "assessment" / "stores"
    write(root / "registers" / "inventory.jsonl",
          [{"id": f"obj-{i}", "kind": k, "name": n, "evidence": EV, "status": "reviewed", "holds_pii": None}
           for i, (k, n) in enumerate([("table", "dbo.Orders"), ("file_dataset", "lake/bronze/erp/orders"),
                                       ("topic", "orders-events"), ("notebook", "nb_load"), ("report", "Daily sales")])])
    # A run with inventory and no rationalization fails its build (exit 3, below): decide every object.
    write(root / "registers" / "rationalization.jsonl",
          [{"object_id": f"obj-{i}", "kind": k, "name": n, "disposition": dp, "status": "reviewed"}
           for i, (k, n, dp) in enumerate([("table", "dbo.Orders", "migrate"), ("file_dataset", "lake/bronze/erp/orders", "migrate"),
                                           ("topic", "orders-events", "defer"), ("notebook", "nb_load", "convert"),
                                           ("report", "Daily sales", "repoint")])])
    (root / "intake.md").write_text("# Intake\n")
    md = build(root)
    s3 = md.split("## 3. Data landscape")[1].split("\n## 4.")[0]
    s4 = md.split("## 4. Workload catalogue")[1].split("\n## 5.")[0]
    assert "| lake/bronze/erp/orders | file_dataset |" in s3 and "| orders-events | topic |" in s3, s3
    assert "2 workloads" in s4 and "lake/bronze" not in s4 and "orders-events" not in s4, s4

# ---------- sufficiency.md as run-layout.md writes it: the header's "State ✅⚠️❌" is no gap ----------
# Eval 6, 2026-11-27: the header holds ⚠️ and ❌, so it was read as a gap row and printed twice in §1.
with tempfile.TemporaryDirectory() as d:
    root = project(Path(d))
    (root / "sufficiency.md").write_text(
        "| Conclusion needed | Evidence required | In hand | State ✅⚠️❌ | If missing |\n"
        "|---|---|---|---|---|\n"
        "| Volumes per table | row counts | none | ❌ | ask the DBA |\n"
        "| Who reads bronze | consumer list | partial | ⚠️ | ask the owner |\n"
        "| Schedules | triggers | yes | ✅ | — |\n")
    md = build(root)
    gaps = md.split("### What the evidence does not yet support")[1].split("\n## ")[0]
    assert gaps.count("| Conclusion needed |") == 1, gaps
    assert "| Volumes per table |" in gaps and "| Who reads bronze |" in gaps and "| Schedules |" not in gaps, gaps
    try:
        from openpyxl import load_workbook
    except ImportError:
        load_workbook = None
    if load_workbook:   # the workbook's Summary counts the gaps, not the header
        wb = load_workbook(root.parent / "out-final" / f"discovery-{root.name}.xlsx")
        summary = {r[0].value: r[1].value for r in wb["Summary"].iter_rows() if r[0].value}
        assert summary.get("Evidence gaps (❌/⚠️)") == 2, summary

print("test_build: ok")

# A run with inventory but no rationalization still gets its draft, and fails loudly.
with tempfile.TemporaryDirectory() as d:
    root = project(Path(d))
    (root / "registers" / "rationalization.jsonl").unlink()
    out = root.parent / "out-unfinished"
    r = subprocess.run([sys.executable, str(HERE / "build_deliverables.py"), str(root), "--out-dir", str(out),
                        "--no-docx", "--include-unreviewed"], capture_output=True, text=True)
    assert r.returncode == 3 and "UNFINISHED" in r.stderr, (r.returncode, r.stderr)
    assert (out / "assessment-report.md").exists()
print("test_build unfinished: ok")


# The five author sections (VEL-1834): the FINAL build refuses to ship without them and writes no
# report; the DRAFT builds, keeps the placeholder and names the missing ones.
with tempfile.TemporaryDirectory() as d:
    root = project(Path(d))
    two = author_file(root, ("decision", "risks"))
    out = root.parent / "out-final-missing"
    r = subprocess.run([sys.executable, str(HERE / "build_deliverables.py"), str(root), "--out-dir", str(out),
                        "--no-docx", "--author-sections", str(two)], capture_output=True, text=True)
    assert r.returncode != 0, (r.returncode, r.stdout, r.stderr)
    for k in ("architecture", "roadmap", "drivers"):
        assert k in r.stderr, (k, r.stderr)
    assert "decision" not in r.stderr.split("missing")[-1], r.stderr
    assert not (out / "assessment-report.md").exists(), "no final report without its five sections"
    assert not (out / f"discovery-{root.name}.xlsx").exists()

    out = root.parent / "out-draft-missing"
    r = subprocess.run([sys.executable, str(HERE / "build_deliverables.py"), str(root), "--out-dir", str(out),
                        "--no-docx", "--include-unreviewed", "--author-sections", str(two)],
                       capture_output=True, text=True)
    assert r.returncode == 0, (r.returncode, r.stderr)
    for k in ("architecture", "roadmap", "drivers"):
        assert k in r.stderr, (k, r.stderr)
    md = (out / "assessment-report.md").read_text()
    assert "Author section `architecture` not provided" in md
    assert "Author section `decision` not provided" not in md

    # A heading with nothing under it is as missing as no heading.
    blank = root / "blank.md"
    blank.write_text("".join(f"## {k}\n\n" + ("" if k == "roadmap" else f"The {k}.\n\n") for k in SECTIONS))
    r = subprocess.run([sys.executable, str(HERE / "build_deliverables.py"), str(root), "--out-dir",
                        str(root.parent / "out-blank"), "--no-docx", "--author-sections", str(blank)],
                       capture_output=True, text=True)
    assert r.returncode != 0 and "roadmap" in r.stderr, (r.returncode, r.stderr)
    assert not (root.parent / "out-blank").exists(), "a refused final creates no output folder"
    # ...and the draft shows the placeholder for it, as the warning says.
    r = subprocess.run([sys.executable, str(HERE / "build_deliverables.py"), str(root), "--out-dir",
                        str(root.parent / "out-blank-draft"), "--no-docx", "--include-unreviewed",
                        "--author-sections", str(blank)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "Author section `roadmap` not provided" in (root.parent / "out-blank-draft" / "assessment-report.md").read_text()

    # A section still "Not agreed yet" is a draft's, never a final's.
    open_one = root / "open.md"
    open_one.write_text("".join(f"## {k}\n\n" + ("Not agreed yet: waves depend on OQ-3 (CFO).\n\n" if k == "roadmap"
                                                 else f"The {k}.\n\n") for k in SECTIONS))
    r = subprocess.run([sys.executable, str(HERE / "build_deliverables.py"), str(root), "--out-dir",
                        str(root.parent / "out-open"), "--no-docx", "--author-sections", str(open_one)],
                       capture_output=True, text=True)
    assert r.returncode == 4 and "still 'Not agreed yet': roadmap" in r.stderr, (r.returncode, r.stderr)

    # A heading spelled differently is named, so the author sees why it does not count.
    odd = root / "odd.md"
    odd.write_text("## Decision — migrate in 3 waves\n\nx\n\n" + "".join(f"## {k}\n\nThe {k}.\n\n" for k in SECTIONS[1:]))
    r = subprocess.run([sys.executable, str(HERE / "build_deliverables.py"), str(root), "--out-dir",
                        str(root.parent / "out-odd"), "--no-docx", "--author-sections", str(odd)],
                       capture_output=True, text=True)
    assert r.returncode == 4 and "## Decision — migrate in 3 waves" in r.stderr, r.stderr

    # A wrong path is said as one, not as five missing sections.
    r = subprocess.run([sys.executable, str(HERE / "build_deliverables.py"), str(root), "--out-dir",
                        str(root.parent / "out-typo"), "--no-docx", "--author-sections", str(root / "author_sections.md")],
                       capture_output=True, text=True)
    assert r.returncode == 2 and "author sections file not found" in r.stderr, r.stderr
print("test_build author sections: ok")

# After the question round (VEL-1835): a CONFLICT every question of which is answered is no longer an
# open risk but a re-review pending; and a final built from sections older than the latest answer warns.
with tempfile.TemporaryDirectory() as d:
    root = project(Path(d))
    reg = root / "registers"
    write(reg / "business_rules.jsonl", [
        rec("BR-1", "reviewed", rule_status="CONFLICT", logic="status <> 9", open_questions=["OQ-9"]),
        rec("BR-2", "reviewed", rule_status="CONFLICT", logic="store <> 'HCM-99'", open_questions=["OQ-8"]),
        rec("BR-3", "reviewed", rule_status="CONFLICT", logic="x > 0"),   # blocked by OQ-7, named only there
    ])
    q = lambda i, st, ans=None, **kw: {"id": f"OQ-{i}", "question": f"q{i}?", "why": "w", "ask": "Owner (name: ?)",
                                       "default": "d", "impact_if_wrong": "high", "blocking": [], "evidence": EV,
                                       "status": st, "answer": ans, **kw}
    write(reg / "open_questions.jsonl", [
        q(9, "answered", "Status 9 is test data; keep excluding it.", reviewed_at="2099-01-01T00:00:00Z"),
        q(8, "open"),
        q(7, "answered", "Yes.", blocking=["X-BR-3"], reviewed_at="2020-01-01T00:00:00Z"),
    ])
    sections = author_file(root)
    sec = build(root).split("### Business rules at risk")[1].split("\n## 10.")[0]
    row = lambda rid: next(l for l in sec.splitlines() if rid in l)
    assert "answered — re-review pending" in row("X-BR-1"), sec
    assert "CONFLICT" in row("X-BR-2") and "re-review" not in row("X-BR-2"), sec
    assert "answered — re-review pending" in row("X-BR-3") and "OQ-7" in row("X-BR-3"), sec

    # A person who reviewed the rule after the answer has spoken: its own status is shown again.
    rules = [rec("BR-1", "reviewed", rule_status="CONFLICT", logic="status <> 9", open_questions=["OQ-9"],
                 reviewed_at="2099-06-01T00:00:00+07:00"),
             rec("BR-4", "reviewed", rule_status="CONFLICT", logic="y", open_questions=["OQ-9", "OQ-404"])]
    write(reg / "business_rules.jsonl", rules)
    sec = build(root).split("### Business rules at risk")[1].split("\n## 10.")[0]
    assert "re-review" not in row("X-BR-1"), sec
    # ...and a question the register does not hold is not an answer.
    assert "re-review" not in row("X-BR-4") and "OQ-404" in row("X-BR-4"), sec

    # The roadmap still naming an answered question warns; one written from the answers does not.
    run = lambda sections: subprocess.run([sys.executable, str(HERE / "build_deliverables.py"), str(root), "--out-dir",
                                           str(root.parent / "out-stale"), "--no-docx", "--author-sections", str(sections)],
                                          capture_output=True, text=True)
    old = root / "old.md"
    old.write_text("".join(f"## {k}\n\n" + ("Phase 0 — settle OQ-9 and OQ-8.\n\n" if k == "roadmap" else f"The {k}.\n\n")
                           for k in SECTIONS))
    r = run(old)
    assert r.returncode == 0 and "the roadmap still names answered OQ-9" in r.stderr and "OQ-8" not in r.stderr.split("answered")[1], r.stderr
    r = run(sections)
    assert "roadmap still names" not in r.stderr, r.stderr
print("test_build answered: ok")

# Changed proposals (VEL-1836): a run copy that differs from the copy a person decided on is pending and
# counted "changed since review"; an identical one is not. The hash is the desktop's, byte for byte.
sys.path.insert(0, str(HERE))
from build_deliverables import record_hash  # noqa: E402
DESKTOP = {"object_id": "obj-07", "name": "Kho dữ liệu — đơn hàng", "kind": "table", "disposition": "migrate", "wave": 1,
           "score": 1.0, "ratio": 0.25, "criteria": {"used": True, "usage_window_days": 396, "complexity": None,
           "z": {"b": 2, "a": [3, {"y": 1, "x": "\"q\"\n"}]}},
           "evidence": [{"source_id": "src-1", "locator": "a.sql:1", "kind": "stated"}], "status": "extracted"}
# recordHash(DESKTOP) from velox-delivery-desktop src/main/machine/discovery-records.ts, 2026-11-30
assert record_hash(DESKTOP) == "c67e8c838113e541f3bbc559556f3036df1ec46d4ee207f3ee3f1416584717f1", record_hash(DESKTOP)
# Numbers and strings JS writes differently from Python: 5e-05, 1e-07, an int past 2^53, -0.0, a lone surrogate.
TRICKY = json.loads(r'{"a":0.00005,"b":1e-7,"c":1e21,"d":12345678901234567890,"e":-0.5,"f":123.456,"g":"x\ud800y",'
                    r'"h":1.5e300,"i":-0.0,"j":100,"k":[2.50,3e-6]}')
assert record_hash(TRICKY) == "facd714291ae2f71f7d79a7dde38f89277b824f0b6ada2df0f270afac4f8e371", record_hash(TRICKY)

with tempfile.TemporaryDirectory() as d:
    root = project(Path(d))
    reg, run9, run10 = root / "registers", root / "runs" / "2026-11-20_run-9", root / "runs" / "2026-11-20_run-10"
    row = lambda oid, disp, kind="table", **kw: {"object_id": oid, "name": f"N{oid}", "kind": kind, "disposition": disp,
                                                "evidence": EV, "status": "extracted", **kw}
    same, old = row("obj-1", "migrate"), row("obj-2", "migrate")
    new = row("obj-2", "defer", notes="OQ-4 keeps it in the source")
    write(run9 / "rationalization.jsonl", [same, old])
    write(run10 / "rationalization.jsonl", [same, new])        # run-10 is the later run, though it sorts first by name
    decided = lambda r: {**r, "status": "reviewed", "reviewed_by": "anna", "reviewed_hash": record_hash(r)}
    write(reg / "rationalization.jsonl", [decided(same), decided(old),
                                          {**row("obj-3", "convert", "procedure"), "status": "reviewed"},
                                          {**row("obj-4", "repoint", "report"), "status": "reviewed"}])
    md = build(root)
    assert "Changed since review: 1" in md and "Nobj-2 (rationalization)" in md, md.split("## 9.")[1][:600]
    assert "Nobj-1 (rationalization)" not in md, "an identical run copy is not a changed proposal"
    assert "of which changed since review: 1" in md
    nine = md.split("## 9.")[1].split("## 10.")[0]
    assert "convert" in nine and "repoint" in nine, nine[:800]                 # workload and consumer words counted

    write(run10 / "rationalization.jsonl", [same, old])
    md = build(root)
    assert "Changed since review" not in md and "of which changed since review: 0" in md

    write(reg / "rationalization.jsonl", [{**decided(same), "target_component": "<catalog>.silver.a"},
                                          {**row("obj-3", "convert", "procedure"), "status": "reviewed"},
                                          {**row("obj-4", "repoint", "report"), "status": "reviewed"}])
    ten = build(root).split("## 10.")[1].split("## 11.")[0]
    assert "No target component yet: procedure 1, report 1" in ten, ten
    # A run copy carrying a credential is never loaded by the desktop, so it is no proposal here.
    leaky = row("obj-1", "defer", evidence=[{"source_id": "s", "locator": "a.py:1", "excerpt": "Password=Etl@2016!"}])
    write(run10 / "rationalization.jsonl", [leaky, old])
    md = build(root)
    assert "Nobj-1 (rationalization)" not in md, "a credential-bearing copy is not a proposal"

    # Scope's own findings count as the latest copy of a finding, as in the desktop.
    f0 = rec("F-1", "extracted", severity="low", category="logic")
    write(run10 / "findings.jsonl", [f0])
    write(reg / "findings.jsonl", [{**f0, "status": "reviewed", "reviewed_hash": record_hash(f0)}])
    (root / "scope").mkdir(exist_ok=True)
    write(root / "scope" / "findings.jsonl", [{**f0, "severity": "high"}])
    assert "X-F-1 (findings)" in build(root)

    # A row with kind null and no target does not crash the mapping.
    write(reg / "rationalization.jsonl", [{**decided(same), "target_component": "x"},
                                          {**row("obj-5", "migrate"), "kind": None, "status": "reviewed"}])
    assert "No target component yet: ? 1" in build(root).split("## 10.")[1]

    # The draft takes run-10 over run-9, like the changed note does.
    write(run9 / "rationalization.jsonl", [row("obj-9", "migrate")])
    write(run10 / "rationalization.jsonl", [row("obj-9", "defer")])
    nine = build(root, "--include-unreviewed").split("## 9.")[1].split("## 10.")[0]
    assert next(l for l in nine.splitlines() if "Nobj-9" in l).count("defer") == 1, nine
print("test_build changed: ok")


# A table kept in the source (VEL-1842): a decision, counted and listed under its own word.
with tempfile.TemporaryDirectory() as d:
    root = project(Path(d))
    write(root / "registers" / "rationalization.jsonl", [
        {"object_id": "obj-1", "name": "dbo.orders", "kind": "table", "disposition": "migrate", "evidence": EV, "status": "reviewed"},
        {"object_id": "obj-2", "name": "dbo.task_status", "kind": "table", "disposition": "keep", "evidence": EV, "status": "reviewed",
         "notes": "OQ-04: stays in Azure SQL for wave 1"}])
    nine = build(root).split("## 9.")[1].split("\n## 10.")[0]
    assert "**2 of 2 objects decided" in nine, nine[:300]
    assert "| keep |" in nine.replace("| keep | undecided", "| keep |") or " keep " in nine, nine[:600]
    assert "kept: stays in the source this wave" in nine
print("test_build keep: ok")
