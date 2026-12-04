#!/usr/bin/env python3
"""Generate the human-facing deliverables from discovery registers.

  python3 build_deliverables.py <assessment/project dir> [--out-dir <dir>] [--include-unreviewed]
                                [--author-sections <file.md>] [--no-docx]

Exit 3 UNFINISHED (files written, no rationalization) · exit 4 FINAL REFUSED (an author section
missing or still "Not agreed yet"; nothing written) · exit 2 the --author-sections file is not there.

Reads   <project>/registers/*.jsonl (or, with --include-unreviewed, also runs/*/ *.jsonl — the
        DRAFT: title suffixed "— DRAFT, unreviewed", banner with the unreviewed count),
        <project>/intake.md, <project>/sufficiency.md
Writes  <out-dir>/discovery-<project>.xlsx      one workbook, tabs in reading order
        <out-dir>/assessment-report.md          generated; author sections merged from --author-sections
        <out-dir>/assessment-report.docx        via pandoc when available (skip with --no-docx)

Stdlib + openpyxl (without openpyxl the .md and .docx are still written; only the .xlsx is skipped). Never invents: every number is followed by its locators; unreviewed records
are excluded unless asked for; placeholders like <catalog> are left visible.
"""
import argparse, datetime, hashlib, json, re, shutil, subprocess, sys
from decimal import Decimal
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import theme  # noqa: E402  — palette, fonts, header wording (scripts/theme.py)

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
except ImportError:  # the report is stdlib-only: without openpyxl only the workbook is skipped (VEL-1683)
    Workbook = None

REVIEWED = {"reviewed", "confirmed", "deferred"}
SEV = {"critical": 0, "high": 1, "medium": 2, "low": 3}
# The decisions a rationalization row can carry, per layer — keep in step with
# discovery-intake/scripts/write_records.py DISPOSITIONS (test_build checks it). Knowing only the data
# layer's words, the report counted every workload's convert / rewrite / keep as undecided.
LAYER_DISPOSITIONS = {"data": ["migrate", "modernize", "retire", "defer", "keep"],
                      "workloads": ["convert", "rewrite", "retire", "keep"],
                      "consumers": ["repoint", "replace", "retire"]}
ALL_DISPOSITIONS = list(dict.fromkeys(d for words in LAYER_DISPOSITIONS.values() for d in words))
# Word budgets for the five hand-written sections. The registers cap excerpts and details; without
# a cap here the prose grew to ~1,900 words and pushed the report past the twelve pages the skill
# argues for. Over budget is a warning, not an error — the author decides.
NOT_AGREED = "not agreed yet"
AUTHOR_CAPS = {"decision": 400, "architecture": 500, "roadmap": 400, "drivers": 300, "risks": 400}


# ---------- loading ----------
def read_jsonl(p: Path):
    out = []
    if not p.exists():
        return out
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError as e:
            sys.stderr.write(f"warn: {p}:{i}: {e}\n")
    return out


def rec_key(r):
    """One record's identity across runs and registers — the key a reviewer's merge replaces by."""
    if r.get("id") or r.get("object_id") or r.get("dimension"):
        return r.get("id") or r.get("object_id") or r.get("dimension")
    if "from" in r and "to" in r:
        return f"{r.get('from')}->{r.get('to')}:{r.get('kind')}"
    return json.dumps(r, sort_keys=True)


def is_open(q):
    """`status` on a question is its review state once a person decides it; only an answer or a close ends it.
    `reviewed` = approved to ask, still open; `answered` (+answer) and `rejected` are closed."""
    return q.get("status", "open") not in ("answered", "closed", "rejected") and not q.get("answer")


def is_answered(q):
    """The test is_open uses, the other way round: an answer, never dropped."""
    return q.get("status") != "rejected" and (q.get("status") == "answered" or bool(q.get("answer")))


def when(ts):
    """An ISO time as UTC for comparing; a time with no zone is UTC, an unreadable one is None."""
    try:
        t = datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)


def rule_question_ids(rule, oq):
    """Every question a rule waits on: those it names (kept even when the register lacks them), and those
    that name it in `blocking`."""
    return list(dict.fromkeys([*(rule.get("open_questions") or []),
                               *(q.get("id") for q in oq if rule.get("id") in (q.get("blocking") or []))]))


def _js_number(x) -> str:
    """A number as JSON.stringify writes it (ECMAScript Number::toString): 1.0 → "1", 5e-05 → "0.00005",
    1e-07 → "1e-7", an int past 2^53 rounded as JS reads it."""
    if isinstance(x, int):
        if abs(x) <= 2 ** 53:
            return str(x)
        x = float(x)
    if x != x or x in (float("inf"), float("-inf")):
        return "null"
    if x == 0:
        return "0"
    sign, digits, exp = Decimal(repr(x)).as_tuple()   # repr is the shortest round-trip, as JS's is
    ds = "".join(map(str, digits)).rstrip("0") or "0"
    exp += len("".join(map(str, digits))) - len(ds)
    k, n = len(ds), exp + len(ds)
    if k <= n <= 21:
        out = ds + "0" * (n - k)
    elif 0 < n <= 21:
        out = ds[:n] + "." + ds[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * (-n) + ds
    else:
        e = n - 1
        out = (ds if k == 1 else ds[0] + "." + ds[1:]) + "e" + ("+" if e >= 0 else "-") + str(abs(e))
    return ("-" if sign else "") + out


LONE_SURROGATE = re.compile("[\ud800-\udfff]")


def canonical_json(v) -> str:
    """The desktop's canonicalJson (velox-delivery-desktop src/main/machine/discovery-records.ts), byte for
    byte: keys sorted at every level, no spaces, numbers as JS writes them, a lone surrogate escaped as JS's
    well-formed stringify does. ponytail: keys outside the BMP sort differently in JS (UTF-16 order) —
    no register key is one."""
    if v is None or isinstance(v, bool):
        return json.dumps(v)
    if isinstance(v, (int, float)):
        return _js_number(v)
    if isinstance(v, str):
        return LONE_SURROGATE.sub(lambda m: "\\u%04x" % ord(m.group()), json.dumps(v, ensure_ascii=False))
    if isinstance(v, list):
        return "[" + ",".join(canonical_json(x) for x in v) + "]"
    return "{" + ",".join(canonical_json(str(k)) + ":" + canonical_json(v[k]) for k in sorted(v)) + "}"


def record_hash(rec) -> str:
    """The desktop's recordHash: sha256 of canonical_json. A decision is stamped with it (`reviewed_hash`);
    a run copy that hashes differently is a changed proposal. test_build pins hashes the desktop computed."""
    return hashlib.sha256(canonical_json(rec).encode("utf-8")).hexdigest()


# The desktop's holdsCredential (discovery-records.ts): a record carrying a credential is never loaded
# there, so it is never a proposal here either.
SECRET_RE = re.compile(r"""\b(?:client_secret|password|passwd|pwd|api_key|access_token|secret)\b["']?\s*[:=]\s*["']?(?![$<*{])[^\s"';,]{4,}""", re.I)
PAT_RE = re.compile(r"\bdapi[0-9a-f]{32}\b")
CREDENTIAL_FIELDS = {"user", "username", "password", "pwd", "secret", "token"}


def holds_credential(rec) -> bool:
    if any(k.lower() in CREDENTIAL_FIELDS and isinstance(v, str) and v.strip() for k, v in rec.items()):
        return True
    texts = [e.get("excerpt") for e in rec.get("evidence") or [] if isinstance(e, dict)]
    return any(isinstance(t, str) and (SECRET_RE.search(t) or PAT_RE.search(t)) for t in texts)


RUN_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})_run-(\d+)(?:-.+)?$")


def run_order(path: Path):
    """Runs in the order they were made, as the desktop orders them: date, then number (run-10 after run-9).
    ponytail: other folder names fall back to code-point order where the desktop uses localeCompare."""
    m = RUN_NAME.match(path.name)
    return (0, m.group(1), int(m.group(2)), path.name) if m else (1, "", 0, path.name)


def pending_proposals(root: Path):
    """What the desktop's review shows as waiting, per register: the latest run copy of every record no
    register holds, or one whose bytes differ from the copy it was decided on (`reviewed_hash`) — "changed
    since review" (VEL-1836: 53 such proposals sat in runs/ while the report said 0). Loaded as the desktop
    loads them: runs in run order, Scope's own findings over the runs', credential-bearing records left out.
    Returns (pending, changed) lists of (register, key, record)."""
    runs = sorted((p for p in (root / "runs").glob("*/") if p.is_dir()), key=run_order) if (root / "runs").exists() else []
    latest = defaultdict(dict)
    for f in [f for run in runs for f in sorted(run.glob("*.jsonl"))] + [root / "scope" / "findings.jsonl"]:
        for r in read_jsonl(f):
            if not holds_credential(r):
                latest[f.stem][rec_key(r)] = r
    pending, changed = [], []
    for reg, recs in latest.items():
        decided = {rec_key(r): r for r in read_jsonl(root / "registers" / f"{reg}.jsonl") if not holds_credential(r)}
        for key, r in recs.items():
            d = decided.get(key)
            if d is None:
                pending.append((reg, key, r))
            elif d.get("reviewed_hash") and record_hash(r) != d.get("reviewed_hash"):
                pending.append((reg, key, r))
                changed.append((reg, key, r))
    return pending, changed


def answered_pending(rule, oq):
    """A CONFLICT whose every question is answered, and that no person has looked at since the last
    answer: the rule comes back in a run with its new rule_status for a person to accept (VEL-1835).
    A question the register lacks is not answered. Once the rule is reviewed after the answer, its own
    rule_status is the truth again — a CONFLICT a person kept stays a CONFLICT."""
    by_id = {q.get("id"): q for q in oq}
    ids = rule_question_ids(rule, oq)
    if not ids or not all(i in by_id and is_answered(by_id[i]) for i in ids):
        return False
    last = [t for t in (when(by_id[i].get("reviewed_at")) for i in ids) if t]
    seen = when(rule.get("reviewed_at"))
    return not (seen and last and seen >= max(last))


def load_registers(root: Path, include_unreviewed: bool):
    names = ["requirements", "business_rules", "inventory", "inventory_tables", "inventory_pipelines",
             "inventory_reports", "dependency_edges", "findings", "open_questions", "rationalization", "readiness"]
    regs = {n: read_jsonl(root / "registers" / f"{n}.jsonl") for n in names}
    if include_unreviewed:
        for run in sorted((root / "runs").glob("*/"), key=run_order) if (root / "runs").exists() else []:
            for n in names:
                regs[n] += read_jsonl(run / f"{n}.jsonl")
    # merge legacy split inventories into one
    regs["inventory"] += regs.pop("inventory_tables") + regs.pop("inventory_pipelines") + regs.pop("inventory_reports")
    # de-dup by id (later wins)
    for n, recs in regs.items():
        seen = {}
        for r in recs:
            seen[rec_key(r)] = r
        regs[n] = list(seen.values())
    if not include_unreviewed:
        for n in ("requirements", "business_rules", "inventory", "findings", "readiness"):
            regs[n] = [r for r in regs[n] if r.get("status") in REVIEWED]
    # a rejection removes the record from every register, whatever its own lifecycle field means
    for n in regs:
        regs[n] = [r for r in regs[n] if r.get("status") != "rejected"]
    return regs


def evidence_kind(rec):
    """The strongest evidence kind a record carries: reproduced > stated > inferred."""
    ks = {e.get("kind") for e in rec.get("evidence", [])}
    return next((k for k in ("reproduced", "stated", "inferred", "external") if k in ks), "none")


def finding_order(f):
    """Carried findings first — what a faithful migration would ship — then by severity."""
    return (0 if f.get("migration_disposition") == "carried" else 1, SEV.get(f.get("severity"), 9))


def locs(rec):
    ls = [e.get("locator") for e in rec.get("evidence", []) if e.get("locator")]
    if not ls and rec.get("source", {}).get("locator"):
        ls = [rec["source"]["locator"]]
    return "; ".join(ls) if ls else "NO LOCATOR"


def stem(text, limit=90):
    """First clause of a question, for routing lists where the full text lives elsewhere.
    Multi-part questions ('X? And who owns it?') cut at the first sentence end."""
    t = " ".join(str(text or "").split())
    for mark in ("? ", "; "):
        i = t.find(mark)
        if 0 < i <= limit:
            return t[: i + 1]
    return t if len(t) <= limit else t[: limit - 1].rsplit(" ", 1)[0] + "…"


def md_text(p: Path):
    return p.read_text(encoding="utf-8") if p.exists() else ""


# ---------- workbook ----------
if Workbook:
    HDR = PatternFill("solid", fgColor=theme.BLUE)
    HDR_FONT = Font(name=theme.FONT, bold=True, color=theme.WHITE, size=10)
    BODY = Font(name=theme.FONT, size=9.5, color=theme.INK)
    ZEBRA = PatternFill("solid", fgColor=theme.ZEBRA)
    RULE = Border(bottom=Side(style="thin", color=theme.LINE))
    WRAP = Alignment(wrap_text=True, vertical="top")
    CENTER = Alignment(wrap_text=True, vertical="top", horizontal="center")
# Column widths by field — the body is 9.5 pt Poppins, so these are reading widths, not data widths.
WIDTHS = {"id": 11, "object_id": 11, "severity": 10, "status": 11, "disposition": 11, "wave": 7, "score": 9, "kind": 12,
          "type": 12, "layer": 10, "priority": 9, "confidence": 10, "inferred": 9, "used": 8, "counted": 10,
          "name": 30, "title": 44, "question": 48, "statement": 52, "why": 44, "detail": 52, "impact": 44, "rationale": 44,
          "needs": 36, "default": 36, "plain": 44, "logic": 36, "evidence": 46, "locator": 34, "email_draft": 60,
          "ask": 24, "owner": 20, "target_component": 30, "target_object": 30, "anchor": 30, "notes": 30}


def chipify(ws, header):
    """Colour the cells of chip columns (severity, status, disposition…) — the brand palette as meaning."""
    cols = [(i, h) for i, h in enumerate(header, 1) if h in theme.CHIP_COLUMNS]
    for i, h in cols:
        for (c,) in ws.iter_rows(min_row=2, min_col=i, max_col=i):
            hit = theme.chip(h, c.value)
            if hit:
                fill, text = hit
                c.fill = PatternFill("solid", fgColor=fill)
                c.font = Font(name=theme.FONT, size=9.5, bold=True, color=text)
                c.alignment = CENTER


def plain(v):
    """A cell value for people: markdown emphasis and code ticks stripped, booleans as marks."""
    if isinstance(v, bool):
        return "✓" if v else "—"
    if isinstance(v, str):
        v = re.sub(r"\*\*(.+?)\*\*", r"\1", v)
        v = re.sub(r"`([^`]*)`", r"\1", v)
        v = re.sub(r"^\s*>\s?", "", v, flags=re.M)
    return v


def sheet(wb, title, header, rows, widths=None, freeze=True):
    ws = wb.create_sheet(title[:31])
    ws.append([theme.header_label(h) for h in header])
    ws.row_dimensions[1].height = 30
    for c in ws[1]:
        c.fill, c.font, c.alignment = HDR, HDR_FONT, Alignment(wrap_text=True, vertical="center")
    for r in rows:
        ws.append(["" if v is None else (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else plain(v)) for v in r])
    for i, h in enumerate(header, 1):
        ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(h) or WIDTHS.get(h, 18)
    for n, row in enumerate(ws.iter_rows(min_row=2), start=2):
        for c in row:
            c.alignment, c.font, c.border = WRAP, BODY, RULE
            if n % 2 == 0:
                c.fill = ZEBRA
    chipify(ws, header)
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "1:1"
    if freeze:
        ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = ws.dimensions
    return ws


def build_xlsx(regs, root, out, axis_c, suff_bad, draft=None):
    wb = Workbook()
    wb.remove(wb.active)
    req, rules, inv, edges, fnd, oq, rat = (regs[k] for k in
        ("requirements", "business_rules", "inventory", "dependency_edges", "findings", "open_questions", "rationalization"))

    # Summary — a cover block, then the counts
    ws = wb.create_sheet("Summary")
    ws.sheet_view.showGridLines = False
    ws.append([f"{root.name} — Databricks assessment" + (" — DRAFT, unreviewed" if draft is not None else "")])
    ws["A1"].font = Font(name=theme.FONT, size=20, bold=True, color=theme.BLUE)
    ws.append([f"Generated {datetime.date.today().isoformat()} · Velox Databricks accelerator · INTERNAL"])
    ws["A2"].font = Font(name=theme.FONT, size=9.5, color=theme.MUTED)
    ws.append([])
    disp = Counter(r.get("disposition") or "undecided" for r in rat)
    rs = Counter(r.get("rule_status", "?") for r in rules)
    hi = [q for q in oq if q.get("impact_if_wrong") == "high" and is_open(q)]
    lines = [["Project", root.name], ["Decision (Axis C)", plain(axis_c) if axis_c else "MISSING — fix intake.md"], [],
             ["Counts", ""], ["Requirements", len(req)], ["Business rules", len(rules)], ["Inventory objects", len(inv)],
             ["Findings", len(fnd)], ["Readiness (lowest scored of 5)", min((x for x in (readiness_score(r) for r in regs["readiness"]) if x), default="not scored")], ["Open questions (open)", sum(1 for q in oq if is_open(q))],
             ["  of which blocking (impact high)", len(hi)], [],
             ["Rationalization", ""]] + [[d, disp.get(d, 0)] for d in ALL_DISPOSITIONS + ["undecided"]] + [[],
             ["Business rules by status", ""]] + [[k, v] for k, v in sorted(rs.items())] + [[],
             ["Evidence gaps (❌/⚠️)", len(suff_bad)]] + [["", " — ".join(c.strip() for c in l.strip().strip("|").split("|")[:2] if c.strip())] for l in suff_bad[:10]]
    for l in lines:
        ws.append(l)
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 36, 110
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    for row in ws.iter_rows(min_row=4):
        for c in row:
            c.font = Font(name=theme.FONT, size=10, bold=(c.column == 1), color=theme.INK)
            c.alignment = WRAP
    # section labels (a row whose B is empty) in brand blue
    for row in ws.iter_rows(min_row=4, max_col=2):
        if row[0].value and row[1].value in (None, "") and not str(row[0].value).startswith(" "):
            row[0].font = Font(name=theme.FONT, size=11, bold=True, color=theme.BLUE)

    rd = {r.get("dimension"): r for r in regs["readiness"]}
    sheet(wb, "Readiness", ["dimension", "score", "counted", "basis", "rationale", "needs", "evidence", "status"],
          [[k, (rd.get(k) or {}).get("score"), readiness_score(rd.get(k)) is not None, (rd.get(k) or {}).get("basis"),
            (rd.get(k) or {}).get("rationale"), (rd.get(k) or {}).get("needs"), locs(rd[k]) if k in rd else None,
            (rd.get(k) or {}).get("status")] for k, _ in READINESS],
          {"rationale": 60, "needs": 40, "evidence": 40})

    sheet(wb, "Decisions", ["id", "question", "why", "ask", "default", "impact_if_wrong", "blocking", "evidence"],
          [[q.get("id"), q.get("question"), q.get("why"), q.get("ask"), q.get("default"), q.get("impact_if_wrong"),
            ", ".join(q.get("blocking", [])), locs(q)] for q in sorted(hi, key=lambda q: q.get("id", ""))],
          {"question": 60, "why": 50, "ask": 24, "default": 40, "evidence": 40})

    sheet(wb, "Rationalization", ["object_id", "kind", "name", "disposition", "wave", "used", "usage_window_days",
                                  "covers_month_end", "complexity", "complexity_source", "on_critical_path",
                                  "rule_status_max", "owner_agreed", "target_component", "blocking", "evidence", "notes"],
          [[r.get("object_id"), r.get("kind"), r.get("name"), r.get("disposition"), r.get("wave"),
            *(r.get("criteria", {}).get(k) for k in ("used", "usage_window_days", "covers_month_end", "complexity",
                                                       "complexity_source", "on_critical_path", "rule_status_max", "owner_agreed")),
            r.get("target_component"), ", ".join(r.get("blocking", [])), locs(r), r.get("notes")] for r in rat],
          {"name": 36, "evidence": 40, "notes": 40})

    sheet(wb, "Findings", ["id", "severity", "category", "layer", "title", "impact", "detail", "when migrated",
                           "evidence kind", "requirements_raised", "questions_raised", "evidence", "status"],
          [[f.get("id"), f.get("severity"), f.get("category"), f.get("layer"), f.get("title"), f.get("impact"),
            f.get("detail"), f.get("migration_disposition") or "NOT SET", evidence_kind(f),
            ", ".join(f.get("requirements_raised", [])), ", ".join(f.get("questions_raised", [])), locs(f), f.get("status")]
           for f in sorted(fnd, key=finding_order)],
          {"title": 48, "impact": 44, "detail": 60, "evidence": 40})

    sheet(wb, "Business Rules", ["id", "name", "rule_status", "logic", "plain", "anchor", "config_driven", "in_spec",
                                 "requirements", "open_questions", "locator", "status"],
          [[r.get("id"), r.get("name"),
            "answered — re-review pending" if r.get("rule_status") == "CONFLICT" and answered_pending(r, regs["open_questions"]) else r.get("rule_status"),
            r.get("logic"), r.get("plain"), (r.get("anchor") or {}).get("identifier"), r.get("config_driven"), r.get("in_spec"),
            ", ".join(r.get("requirements", [])), ", ".join(rule_question_ids(r, regs["open_questions"])), locs(r), r.get("status")] for r in rules],
          {"name": 36, "logic": 40, "plain": 50, "anchor": 30, "locator": 36})

    sheet(wb, "Requirements", ["id", "type", "priority", "title", "statement", "domain", "inferred", "confidence",
                               "conflicts", "open_questions", "target_layer", "target_object", "owner", "evidence", "status"],
          [[r.get("id"), r.get("type"), r.get("priority"), r.get("title"), r.get("statement"), r.get("domain"),
            r.get("inferred"), r.get("confidence"), "; ".join(f"{c.get('source_id')}@{c.get('locator')}: {c.get('note')}" for c in r.get("conflicts", [])),
            ", ".join(r.get("open_questions", [])), (r.get("target_mapping") or {}).get("layer"),
            (r.get("target_mapping") or {}).get("object"), r.get("owner"), locs(r), r.get("status")] for r in req],
          {"title": 44, "statement": 60, "conflicts": 44, "evidence": 40})

    sheet(wb, "Inventory", ["id", "kind", "name", "runner", "owner", "layer_guess", "row_estimate", "size_gb", "schedule", "avg_runtime_min",
                            "run_as", "readers", "writers", "reads", "writes", "consumers", "exec_count_90d", "last_read_at",
                            "last_write_at", "last_exec_at", "orphan", "pii_candidates", "holds_pii", "erasure_reaches", "complexity", "complexity_source",
                            "disposition", "evidence", "status"],
          [[i.get("id"), i.get("kind"), i.get("name"), i.get("runner"), i.get("owner"), i.get("layer_guess"), i.get("row_estimate"), i.get("size_gb"),
            i.get("schedule"), i.get("avg_runtime_min"), i.get("run_as"), ", ".join(i.get("readers", [])), ", ".join(i.get("writers", [])),
            ", ".join(i.get("reads", [])), ", ".join(i.get("writes", [])), ", ".join(i.get("consumers", [])), i.get("exec_count_90d"),
            i.get("last_read_at"), i.get("last_write_at"), i.get("last_exec_at"), i.get("orphan"), ", ".join(i.get("pii_candidates", [])), i.get("holds_pii"), i.get("erasure_reaches"),
            i.get("complexity"), i.get("complexity_source"), i.get("disposition"), locs(i), i.get("status")] for i in inv],
          {"name": 36, "evidence": 36})

    byp = defaultdict(list)
    for q in oq:
        if is_open(q):
            byp[q.get("ask") or "unassigned"].append(q)
    rows = []
    for p, qs in sorted(byp.items()):
        for q in qs:
            draft = (f"Hi {p},\n\nWhile reviewing {locs(q)} we found: {q.get('why')}\n\nQuestion: {q.get('question')}\n"
                     f"If we hear nothing by <date>, we will assume: {q.get('default')}\n\nThanks")
            rows.append([p, q.get("id"), q.get("question"), q.get("why"), q.get("default"), q.get("impact_if_wrong"),
                         ", ".join(q.get("blocking", [])), locs(q), draft])
    sheet(wb, "Open Questions", ["ask", "id", "question", "why", "default", "impact_if_wrong", "blocking", "evidence", "email_draft"],
          rows, {"question": 56, "why": 46, "default": 36, "evidence": 36, "email_draft": 80})

    # Traceability: requirement -> rules -> objects -> questions
    rule_by_id = {r.get("id"): r for r in rules}
    trows = []
    for r in req:
        rls = r.get("related_rules", [])
        objs = sorted({(rule_by_id.get(x) or {}).get("anchor", {}).get("identifier") for x in rls} - {None})
        trows.append([r.get("id"), r.get("title"), ", ".join(rls), ", ".join(objs),
                      (r.get("target_mapping") or {}).get("object"), ", ".join(r.get("open_questions", [])), r.get("status")])
    sheet(wb, "Traceability", ["requirement", "title", "rules", "source_objects", "target_object", "open_questions", "status"],
          trows, {"title": 44, "rules": 30, "source_objects": 40, "target_object": 34})

    # Edges carry object ids; the sheet reads as the Review panel does — names, ids kept beside them.
    obj_name = {r.get("id"): r.get("name") for r in inv if r.get("id") and r.get("name")}
    label = lambda oid: f"{obj_name[oid]} ({oid})" if oid in obj_name else (oid or "")
    sheet(wb, "Dependencies", ["from", "to", "kind", "evidence"],
          [[label(e.get("from")), label(e.get("to")), e.get("kind"), locs(e)] for e in edges],
          {"from": 40, "to": 40, "evidence": 40})

    suff = [[c.strip() for c in l.strip("|").split("|")] for l in md_text(root / "sufficiency.md").splitlines()
            if l.startswith("|") and not re.match(r"^\|\s*-", l)]
    if suff:
        sheet(wb, "Sufficiency", suff[0], suff[1:], widths={h: 40 for h in suff[0]})
    else:
        wb.create_sheet("Sufficiency")

    src_rows = []
    for run in sorted((root / "runs").glob("*/manifest.json")) if (root / "runs").exists() else []:
        m = json.loads(run.read_text(encoding="utf-8"))
        for s in m.get("sources_read", []):
            src_rows.append([m.get("run_id"), s.get("source_id"), s.get("path"), s.get("sha256"), s.get("bytes")])
    sheet(wb, "Sources", ["run", "source_id", "path", "sha256", "bytes"], src_rows,
          widths={"run": 20, "source_id": 16, "path": 60, "sha256": 66, "bytes": 10})

    wb.save(out)


# ---------- report ----------
# The report follows the delivery template: Part A (discovery, 1–5) describes what is there and is
# generated tables only; Part B (assessment, 6–12) is what to do about it. A section with nothing
# behind it prints one sentence — what it needs and what skipping it risks — never filler prose.
# Every data-layer kind of write_records.KINDS is a store (test_build checks it), plus the cache and the export
# that hold personal data too. Measured on evals 6 and 7: lake folders (`file_dataset`) and topics were missing,
# so the workload catalogue listed them as workloads and the PII counts left them out.
STORE_KINDS = {"table", "view", "materialized_view", "sequence", "file_store", "file_dataset", "queue", "topic", "log",
               "object_store", "model", "cache", "export"}
READINESS = [("data", "Data"), ("logic", "Logic / code"), ("governance", "Governance & PII"),
             ("security", "Security"), ("operations", "Operations")]


def readiness_score(r):
    """A dimension's 1–5 score, or None when the rules refuse it: no locator, no score; Security is
    scored only from a SAT run or workspace evidence, because reading code cannot see the posture."""
    s = (r or {}).get("score")
    if not isinstance(s, int) or not 1 <= s <= 5 or locs(r) == "NO LOCATOR":
        return None
    if r.get("dimension") == "security" and r.get("basis") not in ("sat", "workspace"):
        return None
    return s


# ---------- cost review (system tables) ----------
COST_VIEWS = ("cost_by_day", "cost_by_job", "cost_by_warehouse", "jobs", "queries_by_warehouse")


def read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def cost_review(root: Path):
    """The latest cost review's reads, as the desktop saved them under system-tables/<date>/<env>/<view>.json
    (velox-spec databricks-cost-review), and the workspaces it could not measure, with why (system-tables/<date>/
    not_measured.json, saved by the desktop too). None when no cost review ran. Every line of the section comes from
    Velox's files, never from a record or a file the agent wrote; a review saved before not_measured.json existed
    falls back to the run's cost_scope.json.

    Where billing was refused, the desktop also saves its ESTIMATE beside the refusals (<env>/estimate/<view>.json,
    "source": "estimate": SQL warehouse up-time from query history x DBUs an hour of its size x a DBU's list price),
    or estimate/failed.json with why it could not. An estimated view stands in for its refusal here, named in
    `estimated` so the section never calls it billed; the refusal stays in `refused`.

    Billing or not, the desktop saves <env>/governance.json ("source": "workspace"): each SQL warehouse, job and
    interactive cluster with its custom tag KEYS and whether an owner is recorded (never the owner's name or a tag's
    value), and the SQL alerts whose name says they watch cost; {"failed": why} when it could not be read. Each
    workspace that saved one is in `governance`, measured or not."""
    base = root / "system-tables"
    dates = sorted(d.name for d in base.glob("*/") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.name)) if base.exists() else []
    if not dates:
        return None
    date = dates[-1]
    measured, not_measured, governance = [], [], []
    for env_dir in sorted((base / date).glob("*/")):
        gov = read_json(env_dir / "governance.json")
        if isinstance(gov, dict) and gov.get("source") == "workspace":
            governance.append({"name": env_dir.name.upper(), "file": f"system-tables/{date}/{env_dir.name}/governance.json",
                               "body": gov})
        views = {v: read_json(env_dir / f"{v}.json") for v in COST_VIEWS if (env_dir / f"{v}.json").exists()}
        read = {v: b for v, b in views.items() if isinstance(b, dict) and "refused" not in b}
        refused = {v: b["refused"] for v, b in views.items() if isinstance(b, dict) and isinstance(b.get("refused"), str)}
        estimated = {}
        for v in refused:
            b = read_json(env_dir / "estimate" / f"{v}.json")
            if isinstance(b, dict) and b.get("source") == "estimate" and isinstance(b.get("rows"), list):
                estimated[v] = b
        failed = read_json(env_dir / "estimate" / "failed.json")
        name = env_dir.name.upper()
        if read or estimated:
            measured.append({"name": name, "dir": f"system-tables/{date}/{env_dir.name}", "views": {**read, **estimated},
                             "refused": refused, "estimated": set(estimated),
                             "estimate_failed": failed.get("reason") if isinstance(failed, dict) else None})
        elif refused:
            why = next(iter(refused.values()))
            if isinstance(failed, dict) and failed.get("reason"):
                why = f"{why.rstrip('.')}. No estimate either: {failed['reason']}"
            not_measured.append((name, why))
    saved = read_json(base / date / "not_measured.json")
    if saved is None:  # ponytail: older reads only; drop once every desktop saves not_measured.json
        scopes = [read_json(f) for f in sorted((root / "runs").glob("*/cost_scope.json"))] if (root / "runs").exists() else []
        saved = (scopes[-1] if scopes else None) or {}
    for w in (saved.get("not_measured") if isinstance(saved, dict) else None) or []:
        if w.get("workspace") and w["workspace"].upper() not in {n for n, _ in not_measured} | {m["name"] for m in measured}:
            not_measured.append((w["workspace"].upper(), w.get("reason") or "no reason given"))
    return {"date": date, "measured": measured, "not_measured": not_measured, "governance": governance}


def money(v, currency):
    return "—" if v is None else f"{v:,.2f} {currency or ''}".strip()


def cost_section(cr, findings, ev):
    """§8a: what was measured, where, over which dates, at list price; the most expensive jobs and warehouses;
    the workspaces not measured; and the cost and performance findings that change a decision."""
    out = ["\n## 8a. Cost & performance\n\n"]
    for m in cr["measured"]:
        v = m["views"]
        est = m.get("estimated") or set()
        # Each view's own file: an estimated one sits in estimate/, and its amounts are never called billed.
        src = lambda view: f"{m['dir']}/estimate/{view}.json" if view in est else f"{m['dir']}/{view}.json"  # noqa: E731
        cost_col = lambda view: "Estimated cost" if view in est else "List cost"  # noqa: E731
        day = v.get("cost_by_day") or {}
        rows = day.get("rows") or []
        cur = day.get("currency") or next((b.get("currency") for b in v.values() if b.get("currency")), None)
        dbu = sum(r.get("dbu") or 0 for r in rows)
        cost = sum(r.get("list_cost") or 0 for r in rows)
        since, until = day.get("since") or "?", day.get("until") or "?"
        basis = ("ESTIMATED by Velox from SQL warehouse up-time, not billed: billing could not be read"
                 if "cost_by_day" in est else "at list price, not the client's rates")
        out += [f"**{m['name']}** — {since} to {until}: {dbu:,.1f} DBU, {money(cost, cur)} {basis} "
                f"[{src('cost_by_day')}]\n\n" if rows else
                f"**{m['name']}** — {since} to {until}: no billing rows read [{m['dir']}]\n\n"]
        if "cost_by_day" in est:
            out += [f"> {n}\n" for n in day.get("notes") or [] if isinstance(n, str)] + ["\n"]
        jobs = sorted((v.get("jobs") or {}).get("rows") or [], key=lambda r: -(r.get("list_cost") or 0))[:5]
        out += table(["Job", "DBU", cost_col("jobs"), "Runs", "Evidence"],
                     [[r.get("name") or f"job {r.get('job_id')}", r.get("dbu"), money(r.get("list_cost"), cur), r.get("runs"),
                       src("jobs")] for r in jobs])
        whs = sorted((v.get("cost_by_warehouse") or {}).get("rows") or [], key=lambda r: -(r.get("list_cost") or 0))[:5]
        out += (["\n"] + table(["Warehouse", "DBU", cost_col("cost_by_warehouse"), "Evidence"],
                                [[r.get("name") or r.get("warehouse_id"), r.get("dbu"), money(r.get("list_cost"), cur),
                                  src("cost_by_warehouse")] for r in whs])) if whs else []
        out += [f"\n{m['name']}'s {view} was not read{' (estimated instead)' if view in est else ''}: {words}\n"
                for view, words in m["refused"].items()]
        if m.get("estimate_failed"):
            out += [f"\n{m['name']}: no estimate for the views not read: {m['estimate_failed']}\n"]
        out += ["\n"]
    for name, reason in cr["not_measured"]:
        out += [f"{name}: not measured: {reason.rstrip('.')}.\n\n"]
    out += governance_lines(cr.get("governance") or [])
    cf = [f for f in findings if f.get("category") in ("cost", "performance")]
    if not cf:
        return out + ["No cost or performance finding changes a decision.\n"]
    # Grouped by the FinOps Framework domain the cost review gave each finding (cost-performance SKILL.md);
    # a finding without one, or with a domain outside the four, is listed last, never dropped.
    groups = {}
    for f in sorted(cf, key=finding_order):
        d = f.get("finops_domain")
        groups.setdefault(d if isinstance(d, str) and d in FINOPS_DOMAINS else None, []).append(f)
    for domain in [*FINOPS_DOMAINS, None]:
        if domain not in groups:
            continue
        out += [f"\n**{FINOPS_DOMAINS.get(domain, 'Not classified')}**\n\n"]
        out += table(["#", "Severity", "Category", "Finding", "Capability", "Lever", "Saving", "Evidence"],
                     [[f.get("id"), f.get("severity"), f.get("category"), f.get("title"), f.get("finops_capability"),
                       f.get("lever"), saving(f.get("saving")), ev(f)] for f in groups[domain]], 15, "Findings")
    return out


GOVERNANCE_KINDS = ("warehouse", "job", "cluster")


def governance_lines(governance):
    """Tags, owners and cost alerts per workspace, from Velox's governance.json: counts only, never a name of who
    owns what. Account budgets are not in it — a workspace connection cannot see them — so the line says to ask."""
    if not governance:
        return []
    out = ["**Tags, owners and alerts** — read with each workspace's own connection, no admin grant; tag keys and "
           "whether an owner is recorded, never who.\n\n"]
    rows, notes = [], []
    for g in governance:
        b, name = g["body"], g["name"]
        if isinstance(b.get("failed"), str):
            notes.append(f"{name}: tags, owners and alerts not read: {b['failed'].rstrip('.')}. [{g['file']}]\n")
            continue
        res = [r for r in b.get("resources") or [] if isinstance(r, dict) and r.get("kind") in GOVERNANCE_KINDS]
        tagged = [r for r in res if r.get("tag_keys")]
        owned = [r for r in res if r.get("owner") is True]
        listed = ", ".join(f"{n} {k}{'' if n == 1 else 's'}" for k in GOVERNANCE_KINDS
                           if (n := sum(1 for r in res if r["kind"] == k)))
        keys = sorted({k for r in res for k in r.get("tag_keys") or [] if isinstance(k, str)})
        alerts = b.get("alerts") if isinstance(b.get("alerts"), dict) else None
        cost_alerts = [a for a in (alerts or {}).get("cost") or [] if isinstance(a, str)]
        rows.append([name, listed or "none", f"{len(tagged)} of {len(res)}", f"{len(owned)} of {len(res)}",
                     ", ".join(keys) or "—",
                     "not listed" if alerts is None else (", ".join(cost_alerts) or f"none of {alerts.get('total', 0)}"),
                     g["file"]])
        untagged = [f"{r['kind']} {r.get('name') or r.get('id')}" for r in res if not r.get("tag_keys")][:5]
        if untagged:
            notes.append(f"{name}: untagged: {', '.join(untagged)}{' …' if len(res) - len(tagged) > 5 else ''}.\n")
        notes += [f"{name}: {u.get('what')} not listed: {str(u.get('reason')).rstrip('.')}.\n"
                  for u in b.get("unread") or [] if isinstance(u, dict)]
        if b.get("truncated"):
            notes.append(f"{name}: a list was longer than the pages read; the counts are a floor.\n")
    if rows:
        out += table(["Workspace", "Listed", "Tagged", "With owner", "Tag keys", "Cost alerts", "Evidence"], rows)
        out += ["\n"]
    out += [f"{n}\n" for n in notes]
    out += ["Budgets are set on the Databricks account, which a workspace connection cannot see: ask the account "
            "admin whether one covers these workspaces.\n\n"]
    return out


# The FinOps Framework's four domains (finops.org/framework), in its order; the keys are finops_domain's values.
FINOPS_DOMAINS = {
    "understand": "Understand Usage & Cost",
    "value": "Quantify Business Value",
    "optimize": "Optimize Usage & Cost",
    "manage": "Manage the FinOps Practice",
}


def saving(s):
    a = s.get("amount") if isinstance(s, dict) else None
    if isinstance(a, bool) or not isinstance(a, (int, float)):  # "43" from an agent must not cost the whole report
        return None
    return f"about {s['amount']:,} {s.get('currency') or ''} a {s.get('per') or 'month'}, at list price, an estimate".replace("  ", " ")


def gap(needs, risk):
    return f"_Insufficient evidence — needs {needs}; risk if skipped: {risk}._\n"


def cell(v):
    if isinstance(v, bool):
        return "yes" if v else "no"
    return "—" if v in (None, "", []) else " ".join(str(v).split()).replace("|", "\\|")


def table(header, rows, cap=None, tab=None):
    if not rows:
        return []
    out = ["| " + " | ".join(header) + " |\n", "|" + "---|" * len(header) + "\n"]
    out += ["| " + " | ".join(cell(v) for v in r) + " |\n" for r in rows[:cap]]
    if cap and len(rows) > cap:
        out += [f"\n{len(rows) - cap} more — workbook tab *{tab}*.\n"]
    return out


def framework_groups(records):
    """Records outside any framework, and a framework's flows grouped by their `runner` (VEL-1723), in order."""
    rest, groups = [], {}
    for r in records:
        if r.get("runner"):
            groups.setdefault(r["runner"], []).append(r)
        else:
            rest.append(r)
    return rest, groups


def with_frameworks(records, row, group_row):
    """A report table's rows: a framework's flows become one row, at its first flow's place, so a table's
    cap goes to the objects a reader decides one by one. The workbook keeps one row per flow."""
    _, groups = framework_groups(records)
    out, done = [], set()
    for r in records:
        rid = r.get("runner")
        if not rid:
            out.append(row(r))
        elif rid not in done:
            done.add(rid)
            out.append(group_row(rid, groups[rid]))
    return out


def disposition_mix(rows):
    c = Counter(r.get("disposition") or "undecided" for r in rows)
    return " · ".join(f"{w} {c[w]}" for w in ALL_DISPOSITIONS + ["undecided"] if c.get(w))


def volume(i):
    parts = [f"{i['row_estimate']:,} rows" if isinstance(i.get("row_estimate"), int) else None,
             f"{i['size_gb']} GB" if i.get("size_gb") is not None else None,
             f"{i['exec_count_90d']} runs/90d" if i.get("exec_count_90d") is not None else None,
             f"{i['avg_runtime_min']} min/run" if i.get("avg_runtime_min") is not None else None]
    return ", ".join(p for p in parts if p)


def slug(heading):
    """GitHub's heading anchor — pandoc's gfm reader makes the same one, so the links work in the .docx too."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def toc(md):
    """Table of contents from the report's own Part and section headings."""
    out = ["\n## Contents\n\n"]
    for l in md.splitlines()[1:]:
        m = re.match(r"^(#{1,2}) (.+)$", l)
        if m:
            out.append(("" if m.group(1) == "#" else "  ") + f"- [{m.group(2)}](#{slug(m.group(2))})\n")
    return "".join(out)


def name_refs(md, names):
    """An inventory id means nothing to a reader — `obj-35` becomes the object's name, in generated
    tables and in the author's prose alike. Ids nobody can resolve are left visible, never guessed."""
    return re.sub(r"\bobj-[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)*\b",
                  lambda m: f"`{names[m.group(0)]}`" if m.group(0) in names else m.group(0), md)


def draft_banner(n):
    return (f"\n> **Draft built from {n} unreviewed records.** Review them in Velox's Assess step, "
            "then ask for the final report.\n")


def build_md(regs, root, axis_c, suff_bad, author, built_with=None, intake="", names=None, draft=None):
    req, rules, inv, edges, fnd, oq, rat = (regs[k] for k in
        ("requirements", "business_rules", "inventory", "dependency_edges", "findings", "open_questions", "rationalization"))
    # A finding that changes nothing in the migration (`none`) stays in the register and the workbook, out of
    # the report: the reader decides scope and waves, and what changes neither buries what does. `none` hides
    # detail, never a risk: critical/high and security findings stay whatever their disposition.
    fnd_all, fnd = fnd, [f for f in fnd if f.get("migration_disposition") != "none"
                         or f.get("severity") in ("critical", "high") or f.get("category") == "security"]
    A = lambda k: author.get(k, "").strip() and author[k] or f"_Author section `{k}` not provided — pass --author-sections._\n"
    labels = {r.get("object_id"): r.get("name") for r in rat}
    labels.update({i.get("id"): i.get("name") for i in inv if i.get("name")})
    label_of = lambda rid: labels.get(rid) or rid                     # a framework's runner, by id
    ev = lambda r: f"{evidence_kind(r)}: {locs(r)}"
    head = [f"# {root.name} — Discovery & Assessment" + (" — DRAFT, unreviewed" if draft is not None else "") + "\n"]
    # draft = count of unreviewed records in this build (--include-unreviewed); None for the final, registers-only build
    if draft is not None:
        head += [draft_banner(draft)]
    md = []
    # What the assessment was built on, so a reader weeks later can tell which
    # skills and CLI shaped it — the agent passes what its session knows.
    if built_with:
        head += [f"\n> Built with: {built_with}\n"]
    hi = [q for q in oq if q.get("impact_if_wrong") == "high" and is_open(q)]

    # ---------- 1 ----------
    md += ["\n# Part A — Discovery\n", "\n## 1. Executive summary\n\n", (axis_c or "> Axis C missing in intake.md") + "\n\n"]
    rd = {r.get("dimension"): r for r in regs["readiness"]}
    scores = {k: readiness_score(rd.get(k)) for k, _ in READINESS}
    got = [s for s in scores.values() if s]
    unscored = len(READINESS) - len(got)
    if not got:
        md += ["**Readiness: not scored** — no dimension has evidence behind a score yet.\n\n"]
    elif unscored:
        md += [f"**Readiness: at most {min(got)} / 5** — the lowest scored dimension; {unscored} of "
               f"{len(READINESS)} are not scored yet and any of them can pull it lower.\n\n"]
    else:
        md += [f"**Readiness: {min(got)} / 5** — the lowest dimension; an estate is as ready as its weakest part.\n\n"]
    rows = []
    for k, label in READINESS:
        r = rd.get(k)
        if scores[k]:
            rows.append([label, f"{scores[k]} / 5", r.get("rationale"), locs(r)])
        else:
            need = (r or {}).get("needs") or "evidence behind a score"
            if k == "security" and (r or {}).get("basis") not in ("sat", "workspace"):
                need = "a SAT run or workspace evidence — reading code cannot score the posture"
            rows.append([label, "not scored", f"needs {need}", locs(r) if r else None])
    md += table(["Dimension", "Score", "Basis", "Evidence"], rows)

    md += ["\n### Top 5 risks\n\n"]
    top = sorted((f for f in fnd if f.get("severity") in ("critical", "high")), key=finding_order)[:5]
    md += table(["#", "Severity", "Risk", "When migrated", "Evidence"],
                [[f.get("id"), f.get("severity"), f.get("title"), f.get("migration_disposition") or "NOT SET", ev(f)] for f in top]) \
        or ([gap("findings from code or documents", "the recommendation rests on no known risk")] if not fnd_all
            else ["No critical or high finding reviewed.\n"])
    md += ["\n### Recommendation\n\n", A("decision"),
           f"\n{len(hi)} open decision(s) block this — §12.\n",
           "\n### What the evidence does not yet support\n\n"]
    if suff_bad:
        hdr = next((l for l in md_text(root / "sufficiency.md").splitlines() if l.startswith("|") and "Conclusion" in l), None)
        if hdr:
            md += [hdr + "\n", "|" + "---|" * (hdr.count("|") - 1) + "\n"]
        md += [l + "\n" for l in suff_bad]
    else:
        md += ["_no ❌/⚠️ rows in sufficiency.md — confirm that is true._\n"]

    # ---------- Part A ----------
    md += ["\n## 2. Business context & target-state requirements\n\n"]
    axis_a = next((l for l in intake.splitlines() if l.startswith("## Axis A")), None)
    if axis_a:
        md += [axis_a.lstrip("# ") + "\n\n"]
    if req:
        c = Counter((r.get("type"), r.get("status")) for r in req)
        md += ["| Type | reviewed | confirmed | deferred | extracted |\n|---|---|---|---|---|\n"]
        md += [f"| {t} | " + " | ".join(str(c.get((t, s), 0)) for s in ("reviewed", "confirmed", "deferred", "extracted")) + " |\n"
               for t in ("functional", "data", "security", "nonfunctional", "scope", "integration")]
        inf = [r for r in req if r.get("inferred")]
        md += [f"\n{len(req)} requirements · {len(inf)} inferred, awaiting confirmation (§12) · "
               f"{sum(1 for r in req if r.get('conflicts'))} carry a source conflict.\n\n"]
        # NFRs, SLAs, residency and scope live in these types; functional ones are the use cases.
        md += table(["Id", "Type", "Requirement", "Status", "Evidence"],
                    [[r.get("id"), r.get("type"), r.get("title"), r.get("status"), ev(r)]
                     for r in sorted(req, key=lambda r: (r.get("type") == "functional", r.get("id", "")))], 25, "Requirements")
    else:
        md += [gap("documents, transcripts or tickets read by requirements-extraction",
                   "the target is designed against assumed use cases, SLAs and residency")]

    md += ["\n## 3. Data landscape & current-state architecture\n\n"]
    stores = [i for i in inv if i.get("kind") in STORE_KINDS]
    if inv:
        by = defaultdict(list)
        for i in inv:
            by[i.get("kind") or "?"].append(i)
        md += table(["Kind", "Objects", "Holds PII", "PII not classified"],
                    [[k, len(v), sum(1 for i in v if i.get("holds_pii")), sum(1 for i in v if i.get("kind") in STORE_KINDS and i.get("holds_pii") is None)]
                     for k, v in sorted(by.items())])
        comp = Counter((i.get("complexity"), i.get("complexity_source") or "unknown") for i in inv if i.get("complexity"))
        md += ["\nComplexity (by source): " + ", ".join(f"{k}/{s}: {v}" for (k, s), v in comp.items()) + "\n\n"] if comp \
            else ["\nComplexity: not assessed — no Lakebridge Analyzer output; `complexity` left null.\n\n"]
        md += table(["Store", "Kind", "Layer", "Volume", "Holds PII", "Evidence"],
                    [[i.get("name"), i.get("kind"), i.get("layer_guess"), volume(i), i.get("holds_pii"), ev(i)] for i in stores], 25, "Inventory")
    else:
        md += [gap("code, DDL or scanner output (L2–L3)", "a migration scoped against a partial map of where data lives")]

    md += ["\n## 4. Workload catalogue\n\n"]
    wl = [i for i in inv if i.get("kind") not in STORE_KINDS]
    if wl:
        flows = [i for i in wl if i.get("runner")]
        nfw = len({i["runner"] for i in flows})
        of = f" ({len(flows)} of them flows of {nfw} framework{'s' if nfw != 1 else ''})" if flows else ""
        # a flow answers to its runner's owner, so only workloads outside a framework are counted here
        md += [f"{len(wl)} workloads{of} · {sum(1 for i in wl if not i.get('runner') and not i.get('owner'))} with no owner recorded — "
               f"a wave cannot take a workload nobody owns.\n\n"]

        def schedules(fl):
            """Each schedule the flows run on, with its number of flows, "none" last. One schedule never stands
            for flows that do not run on it: on VEL-1722's estate it read "hourly" for six flows, three of which
            have no trigger (review of #17)."""
            count = Counter(str(i["schedule"]) if i.get("schedule") else None for i in fl)
            named = sorted((k for k in count if k), key=lambda k: (-count[k], k))
            parts = [f"{k} ({count[k]})" for k in named] + ([f"none ({count[None]})"] if None in count else [])
            return "various" if len(parts) > 3 else ", ".join(parts)

        def framework_row(rid, fl):
            off = sum(1 for i in fl if i.get("enabled") is False)
            owner = next((i.get("owner") for i in inv if i.get("id") == rid and i.get("owner")), None)
            return [f"{label_of(rid)} — {len(fl)} flows" + (f" ({off} disabled)" if off else ""), "pipeline (flows)",
                    schedules(fl), None, owner or "NOT SET", "workbook tab Inventory"]

        md += table(["Workload", "Kind", "Frequency", "Volume", "Owner", "Evidence"],
                    with_frameworks(wl, lambda i: [i.get("name"), i.get("kind"), i.get("schedule"), volume(i), i.get("owner") or "NOT SET", ev(i)],
                                    framework_row), 40, "Inventory")
    else:
        md += [gap("pipelines, jobs, procedures, endpoints or reports in the inventory, with schedule and owner",
                   "waves are sized without knowing what runs, how often, or who answers for it")]

    md += ["\n## 5. Data dependencies & lineage, including external services\n\n"]
    if edges:
        ids = {i.get("id"): i for i in inv}
        md += ["Edges: " + " · ".join(f"{k} {v}" for k, v in sorted(Counter(e.get("kind") for e in edges).items())) + "\n\n"]
        ext = [[i.get("name"), i.get("kind"), ev(i)] for i in inv if i.get("kind") == "external_consumer"]
        for x in sorted({e.get(s) for e in edges for s in ("from", "to")} - set(ids) - {None}):
            e = next(e for e in edges if x in (e.get("from"), e.get("to")))
            ext.append([x, "not in inventory", ev(e)])
        md += ["**External services and unmapped ends**\n\n"] + table(["Name", "Kind", "Evidence"], ext, 25, "Dependencies") if ext \
            else ["No external service or unmapped end found.\n"]
        nid = lambda x: re.sub(r"[^A-Za-z0-9_]", "_", str(x))
        lbl = lambda x: str((ids.get(x) or {}).get("name") or x).replace('"', "'")
        md += ["\n```mermaid\ngraph LR\n"] + [f'  {nid(e.get("from"))}["{lbl(e.get("from"))}"] -->|{e.get("kind")}| {nid(e.get("to"))}["{lbl(e.get("to"))}"]\n'
                                              for e in edges[:60]] + ["```\n"]
    else:
        md += [gap("code or scanner output that shows reads and writes", "a wave ships without something it depends on")]

    # ---------- Part B ----------
    md += ["\n# Part B — Assessment\n", "\n## 6. Governance, PII & GDPR gaps\n\n"]
    pii = [i for i in inv if i.get("holds_pii")]
    unreached = [i for i in pii if i.get("erasure_reaches") is not True]
    gov = [f for f in fnd if f.get("category") == "governance"]
    if stores or gov:
        md += [f"{len(pii)} surfaces hold personal data; erasure is not proven to reach {len(unreached)} of them; "
               f"{sum(1 for i in stores if i.get('holds_pii') is None)} stores are not yet classified.\n\n"]
        md += table(["Surface", "Kind", "Erasure reaches", "Evidence"],
                    [[i.get("name"), i.get("kind"), "no" if i.get("erasure_reaches") is False else "unknown", ev(i)] for i in unreached], 25, "Inventory")
        md += (["\n"] + table(["#", "Severity", "Finding", "When migrated", "Evidence"],
                              [[f.get("id"), f.get("severity"), f.get("title"), f.get("migration_disposition") or "NOT SET", ev(f)]
                               for f in sorted(gov, key=finding_order)], 15, "Findings")) if gov else []
    else:
        md += [gap("a data-surface inventory with holds_pii and erasure_reaches", "a deletion or residency obligation the target cannot meet")]

    md += ["\n## 7. Databricks security posture\n\n"]
    if scores["security"]:
        r = rd["security"]
        md += [f"**Score: {scores['security']} / 5** — {r.get('rationale')} [{r.get('basis')}: {locs(r)}]\n\n"]
    else:
        md += ["**Not scored — needs a `security-posture` run on the workspace, or SAT results.** The gaps below come from "
               "reading code and configuration; they are not a posture score.\n\n"]
    if (rd.get("security") or {}).get("needs"):
        md += [f"Not assessed: {rd['security']['needs'].removeprefix('not assessed — ')}.\n\n"]
    sec = [f for f in fnd if f.get("category") == "security"]
    md += table(["#", "Severity", "Gap", "When migrated", "Evidence"],
                [[f.get("id"), f.get("severity"), f.get("title"), f.get("migration_disposition") or "NOT SET", ev(f)]
                 for f in sorted(sec, key=finding_order)], 15, "Findings") or ["No security finding recorded.\n"]

    md += ["\n## 8. Technical debt register\n\n"]
    cr = cost_review(root)
    # With a cost review, its findings are read in §8a beside the numbers they rest on, not twice.
    in_debt = ("security", "governance") + (("cost", "performance") if cr else ())
    if fnd_all:
        disp = Counter(f.get("migration_disposition") or "NOT SET" for f in fnd_all)
        md += ["All findings — when migrated: " + " · ".join(f"{k} {v}" for k, v in sorted(disp.items())) + " (`none` stays in the workbook)  \n",
               "Evidence: " + " · ".join(f"{k} {v}" for k, v in sorted(Counter(evidence_kind(f) for f in fnd_all).items())) + "\n\n"]
        md += table(["#", "Severity", "Category", "Layer", "Debt", "When migrated", "Evidence"],
                    [[f.get("id"), f.get("severity"), f.get("category"), f.get("layer"), f.get("title"),
                      f.get("migration_disposition") or "NOT SET", ev(f)]
                     for f in sorted((f for f in fnd if f.get("category") not in in_debt), key=finding_order)], 25, "Findings")
    else:
        md += [gap("findings from legacy-etl-archaeology or requirements-extraction", "debt a faithful migration would carry over unseen")]
    if cr:
        md += cost_section(cr, fnd, ev)

    md += ["\n## 9. Migration complexity & scope\n\n"]
    pending, changed = pending_proposals(root)
    if changed:
        md += [f"> **Changed since review: {len(changed)}** — a later run proposes something else for records already "
               f"decided: {', '.join(f'{label_of(k)} ({reg})' for reg, k, _ in changed[:20])}"
               f"{' …' if len(changed) > 20 else ''}. "
               + ("This draft shows the proposals; " if draft is not None else "This report shows the decided copies; ")
               + "review them (Scope, or the Discovery section) and build again.\n\n"]
    if rat:
        # Scope is the decision this report exists to settle, so it leads with how much of it is
        # actually settled. An undecided share is a number the reader can act on; a table is not.
        dec = sum(1 for r in rat if r.get("disposition") in ALL_DISPOSITIONS and r.get("disposition") != "defer")
        md += [f"**{dec} of {len(rat)} objects decided ({dec * 100 // max(len(rat), 1)}%). "
               f"{len(rat) - dec} undecided or deferred; {sum(1 for r in rat if r.get('blocking'))} blocked on an open question.** "
               f"In scope: migrate + modernize; out: retire; kept: stays in the source this wave; deferred: not yet in or out. "
               f"Workloads: convert and rewrite in, keep stays where it runs, retire out.\n\n"]
        by = defaultdict(Counter)
        for r in rat:
            by[r.get("kind", "?")][r.get("disposition") or "undecided"] += 1
        used = [w for w in ALL_DISPOSITIONS if any(r.get("disposition") == w for r in rat)]
        md += ["| Kind | " + " | ".join(used + ["undecided"]) + " |\n|---|" + "---|" * (len(used) + 1) + "\n"]
        md += [f"| {k} | " + " | ".join(str(c.get(d, 0)) for d in used + ["undecided"]) + " |\n" for k, c in by.items()]
        cx = lambda r: (lambda c: f"{c.get('complexity')} ({c.get('complexity_source') or 'unknown'})" if c.get("complexity") else None)(r.get("criteria") or {})
        joined = lambda vals: ", ".join(dict.fromkeys(str(v) for v in vals if v not in (None, ""))) or None
        md += ["\n"] + table(["Object", "Kind", "Disposition", "Complexity (source)", "Wave", "Blocked by"],
                             with_frameworks(sorted(rat, key=lambda r: (r.get("wave") is None, r.get("wave") or 0)),
                                             lambda r: [r.get("name"), r.get("kind"), r.get("disposition") or "undecided", cx(r), r.get("wave"),
                                                        ", ".join(r.get("blocking", []))],
                                             lambda rid, fl: [f"{label_of(rid)} — {len(fl)} flows", "pipeline (flows)", disposition_mix(fl), None,
                                                              joined(r.get("wave") for r in fl),
                                                              joined(b for r in fl for b in r.get("blocking", []))]),
                             30, "Rationalization")
        ret = [r for r in rat if r.get("disposition") == "retire"]
        md += [f"\nRetire recommendations: {len(ret)} (owner agreed: {sum(1 for r in ret if (r.get('criteria') or {}).get('owner_agreed'))}).\n"]
        manual = sum(1 for r in rat if (r.get("criteria") or {}).get("complexity_source") not in (None, "analyzer"))
        if manual:
            md += [f"\n> {manual} objects carry a manually triaged complexity tier — not measured. Run Lakebridge Analyzer before estimating.\n"]
    else:
        md += [gap("rationalization.jsonl from assessment-synthesis §1", "scope is argued object by object in meetings instead of settled here")]
    risky = [r for r in rules if r.get("rule_status") == "CONFLICT"]
    status_of = lambda r: "answered — re-review pending" if answered_pending(r, oq) else r.get("rule_status")
    pending_rr = sum(1 for r in risky if answered_pending(r, oq))
    md += ["\n### Business rules at risk\n\n" + ("rule_status: " + " · ".join(f"{k} {v}" for k, v in sorted(Counter(r.get("rule_status", "?") for r in rules).items()))
                                                 + (f" ({pending_rr} of the CONFLICT answered — re-review pending)" if pending_rr else "")
                                                 + ". Only CONFLICT rules are listed — they need a person now; CODE-ONLY and CONFIG-ONLY rules reach the Plan step as proposed tests for their tables."
                                                 if rules else "No business rule extracted yet.") + "\n\n"]
    md += table(["Rule", "Status", "Logic", "Ask"], [[f"{r.get('id')} {r.get('name')}", status_of(r), f"`{r.get('logic')}`",
                                                      ", ".join(rule_question_ids(r, oq))] for r in risky], 25, "Business Rules") \
        or ["No rule is CONFLICT.\n"]

    md += ["\n## 10. Target architecture & component mapping\n\n", A("architecture"), "\n"]
    mapped = [r for r in rat if r.get("target_component")]
    _, every_flow = framework_groups(rat)
    md += table(["Object", "Disposition", "Target component"],
                with_frameworks(mapped, lambda r: [r.get("name"), r.get("disposition"), r.get("target_component")],
                                lambda rid, fl: [f"{label_of(rid)} — {len(every_flow[rid])} flows", disposition_mix(every_flow[rid]),
                                                 "per flow — workbook tab Rationalization"]), 30, "Rationalization") \
        or ["_No `target_component` set in rationalization.jsonl — the component mapping is not agreed yet._\n"]
    # Every layer is in the mapping or counted out of it: the review's report lost the orchestration and app
    # layers silently because only rows with a target were listed (VEL-1836).
    unmapped = Counter(r.get("kind") or "?" for r in rat if not r.get("target_component") and r.get("disposition") != "retire")
    if mapped and unmapped:
        md += [f"\n_No target component yet: {', '.join(f'{k} {n}' for k, n in sorted(unmapped.items()))} — "
               "listed in §9 and the workbook, not mapped here._\n"]

    md += ["\n## 11. Recommendations, phased roadmap & cost estimate\n\n", A("roadmap"), "\n"]
    waves = defaultdict(list)
    for r in rat:
        if r.get("wave") is not None:
            waves[r["wave"]].append(r.get("name"))
    md += [f"- Wave {w}: {len(v)} objects\n" for w, v in sorted(waves.items())]
    md += ["\n### Cost estimate\n\n> An estimate: drivers and a range with the assumptions it rests on — not a price. "
           "The price is the delivery lead's.\n\n", A("drivers")]

    md += ["\n## 12. Risk register, assumptions & open decisions\n\n### Risks\n\n", A("risks"), "\n"]
    md += table(["#", "Severity", "Risk", "When migrated", "Requirements", "Questions"],
                [[f.get("id"), f.get("severity"), f.get("title"), f.get("migration_disposition") or "NOT SET",
                  ", ".join(f.get("requirements_raised", [])), ", ".join(f.get("questions_raised", []))]
                 for f in sorted((f for f in fnd if f.get("severity") in ("critical", "high")), key=finding_order)], 20, "Findings")
    md += ["\n### Assumptions\n\nEvery record resting on inference, not on a source — each is an open question until confirmed.\n\n"]
    assumed = [[r.get("id"), n, r.get("title") or r.get("name"), ", ".join(r.get("open_questions") or r.get("questions_raised") or [])]
               for n in ("requirements", "business_rules", "inventory", "findings") for r in regs[n]
               if r.get("inferred") or evidence_kind(r) == "inferred"]
    md += table(["Id", "Register", "Assumption", "Question"], assumed, 25, "Requirements") or ["No inferred record.\n"]
    md += ["\n### Open decisions\n\n"]
    md += table(["#", "Decision", "Owner", "Blocking", "Default if unanswered"],
                [[q.get("id"), q.get("question"), q.get("ask"), ", ".join(q.get("blocking", [])), q.get("default")] for q in hi]) \
        or ["None open.\n"]

    # ---------- Appendix ----------
    md += ["\n# Appendix\n", "\n## A. Evidence\n\n", md_text(root / "sufficiency.md") or "_sufficiency.md missing_\n"]
    md += [f"\nEvery row in this report names its locator. Sources read: workbook tab *Sources*. "
           f"Proposals awaiting review (in a run, not yet decided or changed since the decision; excluded unless "
           f"--include-unreviewed): {len(pending)}, of which changed since review: {len(changed)}.\n"]
    md += ["\n## B. Best-practice references\n\n"]
    refs = defaultdict(list)
    for recs in regs.values():
        for r in recs:
            for e in r.get("evidence", []):
                if e.get("kind") == "external":
                    refs[e.get("locator") or e.get("source_id")].append(r.get("id") or r.get("object_id"))
    md += table(["Reference", "Supports"], [[k, ", ".join(sorted(set(filter(None, v))))] for k, v in sorted(refs.items())]) \
        or ["_No external reference cited._\n"]
    md += ["\n## C. Stakeholder questionnaire\n\nOne list per person. High-impact ones are in §12; email drafts in workbook tab *Open Questions*.\n"]
    hi_ids = {q.get("id") for q in hi}
    byp = defaultdict(list)
    for q in oq:
        if is_open(q):
            byp[q.get("ask") or "unassigned"].append(q)
    for p, qs in sorted(byp.items()):
        md += [f"\n**{p}** — {len(qs)}\n"]
        md += [f"- {q.get('id')}: {stem(q.get('question'))} — §12\n" if q.get("id") in hi_ids
               else f"- {q.get('id')}: {q.get('question')} [{locs(q)}]\n" for q in qs]
    body = name_refs("".join(md), {k: v.replace("|", "/").replace("`", "'") for k, v in (names or {}).items()})
    return "".join(head) + toc(head[0] + body) + body


def parse_author_sections(p: Path):
    """Markdown with '## decision', '## architecture', '## roadmap', '## drivers', '## risks' headings."""
    if not p or not p.exists():
        return {}
    out, key, buf = {}, None, []
    for l in p.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^##\s+(decision|architecture|roadmap|drivers|risks)\s*$", l.strip(), re.I)
        if m:
            if key:
                out[key] = "\n".join(buf).strip() + "\n"
            key, buf = m.group(1).lower(), []
        elif key:
            buf.append(l)
    if key:
        out[key] = "\n".join(buf).strip() + "\n"
    for k, cap in AUTHOR_CAPS.items():
        n = len(out.get(k, "").split())
        if n > cap:
            print(f"warning: author section '{k}' is {n} words, over the {cap}-word budget. "
                  f"Prose past the budget is usually description, not decision — cut it or move it "
                  f"into a record with a locator.", file=sys.stderr)
    return out


SEPARATOR = re.compile(r"^\|\s*:?-")


def evidence_gaps(text: str) -> list:
    """sufficiency.md's rows still short of evidence (❌ or ⚠️), never a table's header: run-layout.md's
    header reads "State ✅⚠️❌", so an emoji match alone took it for a gap, counted it in the Summary and
    printed it twice in §1 (eval 6, 2026-11-27). A header is the row a |---| line follows."""
    lines = text.splitlines()
    return [l for i, l in enumerate(lines)
            if l.startswith("|") and not SEPARATOR.match(l)
            and not (i + 1 < len(lines) and SEPARATOR.match(lines[i + 1]))
            and ("❌" in l or "⚠️" in l)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project_dir")
    ap.add_argument("--out-dir", default=None, help="default: parent of project dir")
    ap.add_argument("--include-unreviewed", action="store_true")
    ap.add_argument("--author-sections", default=None)
    ap.add_argument("--no-docx", action="store_true")
    ap.add_argument("--built-with", default=None,
                    help='one line naming the pack, skills and CLI versions, e.g. '
                         '"databricks-discovery 0.2.0 · Databricks agent skills 0.2.22 · Databricks CLI 1.18.0"')
    a = ap.parse_args()
    root = Path(a.project_dir).resolve()
    out = Path(a.out_dir).resolve() if a.out_dir else root.parent

    regs = load_registers(root, a.include_unreviewed)
    draft = sum(1 for recs in regs.values() for r in recs if r.get("status") == "extracted") if a.include_unreviewed else None
    intake = md_text(root / "intake.md")
    axis_c = "\n".join(l for l in intake.splitlines() if l.strip().startswith(">"))
    suff_bad = evidence_gaps(md_text(root / "sufficiency.md"))
    if a.author_sections and not Path(a.author_sections).is_file():
        print(f"author sections file not found: {a.author_sections}", file=sys.stderr)
        sys.exit(2)
    author = parse_author_sections(Path(a.author_sections)) if a.author_sections else {}
    # The five sections are the report's target design; a migration's reader decides on them. The
    # FINAL build refuses to ship without them and writes nothing; the DRAFT keeps the placeholder
    # and says which are missing (VEL-1834: two runs shipped "Author section not provided").
    missing = [k for k in AUTHOR_CAPS if not author.get(k, "").strip()]
    # A draft section whose input is not agreed opens with "Not agreed yet" (discovery-intake); the
    # final replaces it with the agreed text, so one still open is as missing as an absent one.
    pending = [k for k in AUTHOR_CAPS if author.get(k, "").strip().lower().startswith(NOT_AGREED)]
    if (missing or pending) and draft is None:
        found = [l.strip() for l in md_text(Path(a.author_sections)).splitlines()   # headings the parser did not take
                 if l.startswith("## ") and l.strip()[3:].strip().lower() not in AUTHOR_CAPS] if a.author_sections else []
        print("FINAL REFUSED: " + "; ".join(filter(None, [
                  f"author sections missing: {', '.join(missing)}" if missing else "",
                  f"still 'Not agreed yet': {', '.join(pending)}" if pending else ""]))
              + (f" (headings not recognised: {', '.join(found)}; expected exactly ## decision, ## architecture, "
                 "## roadmap, ## drivers, ## risks)" if missing and found else "")
              + " — write them in author-sections.md (§6) and pass --author-sections; nothing was written.",
              file=sys.stderr)
        sys.exit(4)
    out.mkdir(parents=True, exist_ok=True)
    # Sections written before the answers still ask what was answered (VEL-1835: Phase 0 listed
    # questions answered a minute after the report was built). Read the roadmap, not a file date:
    # a copy, a checkout or a save moves the date and says nothing about the text.
    answered = [q.get("id") for q in regs["open_questions"] if q.get("id") and is_answered(q)]
    stale = [i for i in answered if re.search(rf"\b{re.escape(i)}\b", author.get("roadmap", ""))]
    if stale:
        print(f"warning: the roadmap still names answered {', '.join(stale)} — rewrite the sections from the "
              "answers (§6 Final) before calling this report final.", file=sys.stderr)
    if missing:
        print(f"warning: author sections missing: {', '.join(missing)} — the draft shows a placeholder for each.",
              file=sys.stderr)

    xlsx = out / f"discovery-{root.name}.xlsx"
    if Workbook:
        build_xlsx(regs, root, xlsx, axis_c, suff_bad, draft)
        print(f"wrote {xlsx}")
    else:
        print("openpyxl not installed — workbook (.xlsx) skipped; the report is still written. Install it with "
              "`python3 -m pip install openpyxl` (Windows: `py -3 -m pip install openpyxl`) and rerun for the workbook.")
    md_path = out / "assessment-report.md"
    # Names come from every record, reviewed or not: an id pointing at an unreviewed object still
    # deserves its name rather than a bare tag.
    names = {r.get("id") or r.get("object_id"): r.get("name") for n in ("inventory", "rationalization")
             for r in load_registers(root, True)[n] if r.get("name")}
    md_path.write_text(build_md(regs, root, axis_c, suff_bad, author, a.built_with, intake, names, draft), encoding="utf-8")
    print(f"wrote {md_path}" + (f"\nDRAFT — {draft} unreviewed records included" if draft is not None else ""))
    if not a.no_docx and shutil.which("pandoc"):
        docx = out / "assessment-report.docx"
        ref = Path(__file__).resolve().parent.parent / "assets" / "reference.docx"
        cmd = ["pandoc", "-f", "gfm", str(md_path), "-o", str(docx)]
        if ref.exists():
            cmd[3:3] = ["--reference-doc", str(ref)]   # KMS styles: Poppins, Electric Blue headings, INTERNAL footer
        r = subprocess.run(cmd, capture_output=True, text=True)
        print(f"wrote {docx}" if r.returncode == 0 else f"pandoc failed: {r.stderr.strip()}")
    elif not a.no_docx:
        print("pandoc not found — .docx skipped")
    # The files above are always written (every run ends with a draft), but a run whose inventory
    # has no rationalization is not finished: the report's scope section is empty. Say so loudly
    # and fail, so the run writes rationalization.jsonl (§1) and builds again.
    if regs["inventory"] and not regs["rationalization"]:
        print(f"UNFINISHED: {len(regs['inventory'])} inventory objects and no rationalization.jsonl — write one "
              "record per object (§1; a model is always defer), then rebuild.", file=sys.stderr)
        sys.exit(3)


if __name__ == "__main__":
    main()
