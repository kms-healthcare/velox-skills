#!/usr/bin/env python3
"""write_records.py — put records into a run's register, validated, one JSON line each.

    python3 write_records.py <run-dir> <register> <records.json | ->

<records.json> is a JSON array (or JSON Lines) of records. Each is checked against the rules in
references/run-layout.md — an id with the register's prefix, at least one evidence entry with a
locator, excerpts within budget, a business rule's rule_status — then upserted by id (rationalization by object_id, edges by from|to|kind) into <run-dir>/<register>.jsonl (a second
write of the same id replaces, it never duplicates). `status` defaults to `extracted`.

Why a script: measured 2026-10-08, an agent wrote 27 KB of records INSIDE a Python file that
printed them as JSONL, because the shell guard refuses `python -c` and the write tool takes one
file at a time. Records that live in a throwaway script are records the reviewer cannot find.
Stdlib only.
"""
import json
import os
import re
import sys
from pathlib import Path

PREFIX = {
    "source_systems": ("SYS-",),           # one per system the code and documents reach — written FIRST
    "requirements": ("FR-", "DR-", "SEC-", "NFR-", "SCOPE-", "INT-"),
    "business_rules": ("BR-",),
    "inventory": ("obj-",),
    "findings": ("FND-",),
    "open_questions": ("OQ-",),
    "rationalization": ("obj-",),          # keyed by object_id — one row per inventory object
    "readiness": ("RDY-",),
}
# The three layers the Scope step lists an estate in (velox-spec `databricks-assess-approved-scope`,
# 2026-10-20): the data a migration moves, the code that produces it, what reads it. A kind outside
# the list is refused with the list, so "GET /stats" never sits beside a table as a thing to migrate.
KINDS = {
    "data": ("table", "view", "materialized_view", "sequence", "file_store", "file_dataset", "queue", "topic", "log", "object_store", "model"),
    "workloads": ("procedure", "function", "ssis_package", "etl_job", "pipeline", "notebook", "job", "service", "cache"),
    "consumers": ("report", "dashboard", "external_consumer", "api_endpoint", "ui_view", "application", "export", "feed"),
}
ALL_KINDS = tuple(k for kinds in KINDS.values() for k in kinds)
# One record per data object: a name that reads as several ("orders, clicks and payments") cannot be
# ticked in or out one by one on the Scope step. Measured 2026-10-19: five Kafka topics in one record.
SEVERAL = re.compile(r",\s|\s(and|&)\s")
DISPOSITIONS = {
    "data": ("migrate", "modernize", "retire", "defer", "keep"),
    "workloads": ("convert", "rewrite", "retire", "keep"),
    "consumers": ("repoint", "replace", "retire"),
}
NEEDS_EVIDENCE = {"source_systems", "requirements", "business_rules", "inventory", "findings", "open_questions", "dependency_edges"}
# A source system is named, never signed in to: the desktop refuses a record that carries a credential
# and says so by key, so the refusal happens here first, where the agent can fix it.
CREDENTIAL_KEY = re.compile(r"^(user(name)?|login|pass(word|wd)?|pwd|token|secret|api_?key|credentials?|dsn|connection_?string)$", re.I)
CREDENTIAL_TEXT = re.compile(r"(password|passwd|pwd|token|secret)\s*[=:]\s*\S|dapi[0-9a-f]{8,}|bearer\s+\S{8,}|://[^/\s]+:[^/\s]+@", re.I)
EXCERPT_MAX = 120
TEXT_MAX = {"findings": "detail", "requirements": "statement"}
# A record a person reviews explains itself as data (velox-spec `databricks-guided-review`): what it is,
# what accepting it means for the migration, the risk if the decision is wrong, and a recommendation
# with a confidence a person can read. The card, the chat and the report all show these same fields.
EXPLAINED = {"source_systems", "requirements", "business_rules", "inventory", "dependency_edges", "findings", "open_questions"}
# Plain facts — an object and its row count, an edge the code shows — need a meaning, not a judgement:
# impact, risk and the recommendation are optional there (Bartosz, 2026-10-16). Everything else a person
# decides carries all four.
FACTS = {"inventory", "dependency_edges"}
EXPLAIN_MAX = 160
# The rule_status table in legacy-etl-archaeology/SKILL.md step 3 — keep the two in step.
RULE_STATUSES = ("VERIFIED", "CONFLICT", "CODE-ONLY", "DOC-ONLY", "CONFIG-ONLY", "DEAD", "UNRESOLVED")
# VERIFIED means code and docs agree, so it needs evidence in CODE (Addepto, VEL-1685: rules taken from a
# KPI document were labelled VERIFIED and never matched to code). Evidence is code when its source_type is
# "code", or its locator is a `file:line` (or bare file) whose extension is a code / ETL / pipeline file.
# A document locator — `p.N §x`, `sheet!cell`, a .md/.docx/.pdf/.xlsx file, an interview timestamp — is not.
CODE_LOCATOR = re.compile(r"\.(sql|prc|pks|pkb|bteq|dtsx|dsx|rdl|xml|json|ya?ml|ipynb|py|scala|r|java|cs|kt|go|ts|js|sh|ps1)(:|$)", re.I)
RECOMMENDATION_DECISIONS = ("accept", "reject", "defer")
# The FinOps Framework place a cost review gives a finding (cost-performance SKILL.md, the mapping table).
# Optional — older records carry none — but a value outside the lists is refused: the dashboard drops it.
FINOPS_DOMAINS = ("understand", "value", "optimize", "manage")
LEVERS = ("usage", "rate", "architecture")
CONFIDENCE_WORDS = ("high", "medium", "low")


def key(register, rec):
    if register == "dependency_edges":
        return f"{rec.get('from')}|{rec.get('to')}|{rec.get('kind')}"
    if register == "rationalization":
        return rec.get("object_id")
    return rec.get("id")


def problems(register, rec):
    out = []
    if register == "dependency_edges":
        for f in ("from", "to", "kind"):
            if not rec.get(f):
                out.append(f"missing {f}")
    else:
        field = "object_id" if register == "rationalization" else "id"
        rid = rec.get(field) or ""
        if not rid.startswith(PREFIX.get(register, ("",))):
            out.append(f"{field} {rid!r} does not start with {' / '.join(PREFIX.get(register, ()))}")
    if register in NEEDS_EVIDENCE:
        ev = rec.get("evidence") or []
        if not ev:
            out.append("no evidence — no locator, no record")
        for e in ev:
            if not e.get("locator"):
                out.append("evidence without a locator")
            if len(e.get("excerpt") or "") > EXCERPT_MAX:
                out.append(f"excerpt over {EXCERPT_MAX} chars")
    field = TEXT_MAX.get(register)
    if field and len(rec.get(field) or "") > 300:
        out.append(f"{field} over 300 chars — if it needs more, it is two records")
    if register in EXPLAINED:
        out += explanation_problems(register, rec)
    if register == "source_systems":
        for f in ("name", "engine"):
            if not rec.get(f):
                out.append(f"missing {f}")
        out += credential_problems(rec)
    if register == "inventory" and not str(rec.get("system") or "").startswith("SYS-"):
        out.append("missing system (SYS-<n>) — every object belongs to a source system")
    if register == "inventory":
        kind = rec.get("kind")
        if kind not in ALL_KINDS:
            out.append(f"kind {kind!r} is not one of {' / '.join(ALL_KINDS)}")
        elif kind in KINDS["data"] and SEVERAL.search(str(rec.get("name") or "")):
            out.append(f"one record per object: {rec.get('name')!r} names several — write one record each")
    if register == "business_rules":
        s = rec.get("rule_status")
        if s not in RULE_STATUSES:
            out.append(f"rule_status {s!r} is not one of {' / '.join(RULE_STATUSES)}")
        elif s == "VERIFIED" and not any(
                e.get("source_type") == "code" or CODE_LOCATOR.search(str(e.get("locator") or "").strip())
                for e in rec.get("evidence") or []):
            out.append("rule_status VERIFIED needs evidence in code (a .sql/.py/.dtsx/… file:line, or source_type "
                       "\"code\") — a rule found only in documents is DOC-ONLY until it is matched to code")
    if register == "rationalization":
        d = rec.get("disposition")
        allowed = tuple(dict.fromkeys(x for v in DISPOSITIONS.values() for x in v))
        if d is not None and d not in allowed:
            out.append(f"disposition {d!r} is not one of {' / '.join(allowed)}")
    amount = (rec.get("saving") or {}).get("amount") if isinstance(rec.get("saving"), dict) else None
    if amount is not None and (isinstance(amount, bool) or not isinstance(amount, (int, float))):
        out.append(f"saving.amount {amount!r} must be a number (43, not \"43\")")
    out += finops_problems(rec)
    return out


def finops_problems(rec):
    """finops_domain and lever within their lists; a lever only on an optimize record; a capability is a name."""
    out = []
    domain, lever, capability = rec.get("finops_domain"), rec.get("lever"), rec.get("finops_capability")
    if domain is not None and domain not in FINOPS_DOMAINS:
        out.append(f"finops_domain {domain!r} is not one of {' / '.join(FINOPS_DOMAINS)}")
    if lever is not None:
        if lever not in LEVERS:
            out.append(f"lever {lever!r} is not one of {' / '.join(LEVERS)} (or null)")
        elif domain != "optimize":
            out.append(f"lever {lever!r} is set only on an optimize finding — null for finops_domain {domain!r}")
    if capability is not None and not (isinstance(capability, str) and capability.strip()):
        out.append("finops_capability must be the capability's name, or absent")
    return out


def explanation_problems(register, rec):
    """meaning / impact / risk within budget, and a recommendation {decision, reason, confidence}."""
    out = []
    needed = ("meaning",) if register in FACTS else ("meaning", "impact", "risk")
    for f in needed:
        v = rec.get(f)
        if not (isinstance(v, str) and v.strip()):
            out.append(f"missing {f} — a reviewer must not have to guess")
        elif len(v) > EXPLAIN_MAX:
            out.append(f"{f} over {EXPLAIN_MAX} chars")
    for f in ("impact", "risk"):
        v = rec.get(f)
        if f not in needed and isinstance(v, str) and len(v) > EXPLAIN_MAX:
            out.append(f"{f} over {EXPLAIN_MAX} chars")
    rec_ = rec.get("recommendation")
    if rec_ is None and register in FACTS:
        return out
    if not isinstance(rec_, dict):
        out.append("missing recommendation {decision, reason, confidence}")
        return out
    if rec_.get("decision") not in RECOMMENDATION_DECISIONS:
        out.append(f"recommendation.decision must be one of {' / '.join(RECOMMENDATION_DECISIONS)}")
    reason = rec_.get("reason")
    if not (isinstance(reason, str) and reason.strip()):
        out.append("missing recommendation.reason")
    elif len(reason) > 120:
        out.append("recommendation.reason over 120 chars")
    if rec_.get("confidence") not in CONFIDENCE_WORDS:
        out.append(f"recommendation.confidence must be one of {' / '.join(CONFIDENCE_WORDS)} — a word, never a number")
    return out


def credential_problems(rec, path=""):
    """Keys that are credentials, and values that look like one, anywhere in a source_systems record."""
    out = []
    if isinstance(rec, dict):
        for k, v in rec.items():
            if CREDENTIAL_KEY.match(str(k)):
                out.append(f"{path}{k} holds a credential — name the system, never how to sign in")
            else:
                out += credential_problems(v, f"{path}{k}.")
    elif isinstance(rec, list):
        for i, v in enumerate(rec):
            out += credential_problems(v, f"{path}{i}.")
    elif isinstance(rec, str) and CREDENTIAL_TEXT.search(rec):
        out.append(f"{path.rstrip('.')} looks like a credential — name the system, never how to sign in")
    return out


def load(src):
    text = sys.stdin.read() if src == "-" else Path(src).read_text()
    text = text.strip()
    if text.startswith("["):
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def write(run_dir, register, records):
    if register not in PREFIX and register != "dependency_edges":
        raise SystemExit(f"unknown register {register!r}; one of {sorted(PREFIX) + ['dependency_edges']}")
    bad = {}
    for rec in records:
        p = problems(register, rec)
        if p:
            bad[key(register, rec)] = p
    if bad:
        for k, p in bad.items():
            print(f"REFUSED {k}: {'; '.join(p)}", file=sys.stderr)
        raise SystemExit(f"{len(bad)} of {len(records)} records refused; nothing written")
    path = Path(run_dir) / f"{register}.jsonl"
    existing = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                existing[key(register, r)] = r
    added = replaced = 0
    for rec in records:
        rec.setdefault("status", "extracted")
        k = key(register, rec)
        replaced += k in existing
        added += k not in existing
        existing[k] = rec
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in existing.values()))
    return added, replaced, len(existing)


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 3:
        raise SystemExit(__doc__)
    run_dir, register, src = argv
    added, replaced, total = write(run_dir, register, load(src))
    print(f"{register}: +{added} new, {replaced} replaced, {total} in {Path(run_dir) / (register + '.jsonl')}")
    consume_draft(run_dir, src)


def consume_draft(run_dir, src):
    """A draft file inside the run folder is spent once its records are in the register.

    Measured 2026-11-12: an agent wrote each register as a JSON draft under `<run>/tools/` (the
    write tool takes a file), passed it here, and left eight drafts beside the registers — a second
    copy of every record that the reviewer meets in Changes and nobody updates. The records are in
    `<register>.jsonl` now, so the draft goes, and its folder with it when that leaves it empty.
    A file outside the run folder is the caller's and stays.
    """
    if src == "-":
        return
    # Only `<run>/tools/`, where drafts live (run-layout.md): never a register, the manifest, a
    # pack script's own output (`posture.json`) or a copied source, whatever the caller passed.
    draft = Path(os.path.abspath(src))
    tools = Path(os.path.abspath(run_dir)) / "tools"
    if tools not in draft.parents or draft.suffix not in (".json", ".jsonl"):
        return
    draft.unlink()
    folder = draft.parent
    while folder != tools.parent and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent


if __name__ == "__main__":
    main()
