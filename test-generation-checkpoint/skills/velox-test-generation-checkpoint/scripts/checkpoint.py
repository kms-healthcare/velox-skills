#!/usr/bin/env python3
"""The quality checkpoint of a test-generation run: must a person look at these cases, and who.

    python3 -B checkpoint.py <cases.md> <facts.json> --record <checkpoint.md> [--json <file>]

The tag comes from this script, not from the model judging its own cases. Two layers:
- hard triggers (po-adjustment, risk-escalation, blocked-access): any one pauses the run and names
  who acts, whatever the score;
- otherwise tgq_score, 0-100, from six criteria, banded into test-gen-ready, tester-review and
  test-gen-rework.
The score is computed even when a hard trigger fired, for calibration; it decides nothing then.

Every threshold is a setting (SETTINGS). The facts file changes one with an entry of its `settings`
list that names its source (a team rule, the member); the record lists each change.

cases.md is read as test-generation writes it: one `### <Action> · <Key> · [Kind] - title` entry per
case, with the default body, a team's own or a Gherkin one. A file with no `###` entry is read as
Gherkin `Scenario:` blocks. The facts file holds what only the run knows; SKILL.md gives its shape.

Exit 0 = test-gen-ready, 1 = paused (any other tag), 2 = usage error.
Python 3.8+, standard library only.
"""
import copy
import json
import re
import sys
from pathlib import Path

READY, REVIEW, REWORK = "test-gen-ready", "tester-review", "test-gen-rework"
PO, RISK, BLOCKED = "po-adjustment", "risk-escalation", "blocked-access"

# Who acts on each tag, what they do, and the record's Apply line.
ACTIONS = {
    PO: (
        "PO/BA + dev",
        "resolve the mismatch between the requirement and the implementation first; test "
        "generation stays paused until the ticket or its criteria are corrected",
        "paused until the ticket or its criteria are corrected",
    ),
    RISK: (
        "a tester + a lead/PM sign-off",
        "inspect the cases as for tester-review, then a second reviewer signs off",
        "paused until a tester and a lead/PM sign off",
    ),
    BLOCKED: (
        "whoever owns the permissions",
        "fix the access and run again; no quality judgment is possible until the source is read",
        "paused until the access is fixed and the run is done again",
    ),
    READY: (
        "nobody",
        "the run goes on; the confirmation before writing to the test tool still applies",
        "may go on after the confirmation",
    ),
    REVIEW: (
        "the tester",
        "resolve the ambiguity (confirm a reading, fill a mapping gap), then confirm",
        "paused until the tester confirms",
    ),
    REWORK: (
        "the tester",
        "reject the cases and ask for them to be generated again against the gaps the score names",
        "paused: the cases are generated again",
    ),
}

# The defaults. A rule changes one through the facts file's `settings`, never this table.
SETTINGS = {
    "points": {
        "coverage": 25,
        "one_reading": 20,
        "negative_cases": 20,
        "stable_count": 15,
        "sources": 10,
        "format": 10,
    },
    "ready_from": 80,
    "review_from": 60,
    "count_drop_pct": 8,
    "count_rise_pct": 30,
    "sources_needed": 4,
    "in_progress_statuses": ["In Progress", "In Development", "Active"],
    "high_priorities": ["Highest", "High", "Critical", "Blocker", "Urgent", "P0", "P1", "1"],
    "risk_labels": ["risk-high"],
    "negative_title_kinds": ["Negative", "Security"],
    "negative_test_type_words": ["Negative", "Error", "Security"],
    "negative_tags": ["negative", "error", "error-path", "negative-path", "security", "invalid"],
}
CRITERIA = [
    ("coverage", "coverage"),
    ("one_reading", "one reading"),
    ("negative_cases", "negative cases"),
    ("stable_count", "a stable count"),
    ("sources", "sources"),
    ("format", "format"),
]
SOURCES = [
    ("requirement", "the requirement"),
    ("test_notes", "test notes"),
    ("code", "code"),
    ("unit_tests", "unit tests"),
    ("e2e_tests", "dev E2E tests"),
]
DEFAULT_SECTIONS = [
    "Precondition",
    "Test Data",
    "Test Steps",
    "Expected Result",
    "Remarks",
    "Test Type",
    "SFDIPOT Category",
    "Mapping",
    "Feature",
]
PLACEHOLDERS = ("<per AC — TBD>", "<heuristic — needs confirmation>")

FENCE_RE = re.compile(r"^\s*(```|~~~)")
HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*#*\s*$")
LABEL_RE = re.compile(r"^(Add|Update|Delete)\s*·\s*(.+?)\s*·\s*(.+)$", re.IGNORECASE)
LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
KIND_RE = re.compile(r"^\[([^\]]+)\]\s*-\s*\S")
SCENARIO_RE = re.compile(
    r"^\s*(?:Scenario Outline|Scenario Template|Scenario|Example)\s*:\s*(.+?)\s*$", re.IGNORECASE
)
FEATURE_RE = re.compile(r"^\s*Feature\s*:", re.IGNORECASE)
TAG_LINE_RE = re.compile(r"^\s*@\S+(?:\s+@\S+)*\s*$")
COVERS_RE = re.compile(r"\bCovers\s*:\s*([^\n·|]+)", re.IGNORECASE)
TEST_TYPE_RE = re.compile(r"^\s*Test Type\s*:\s*(.*)$", re.IGNORECASE | re.MULTILINE)
REASON_RE = re.compile(r"^\s*Reason\s*:\s*\S", re.IGNORECASE | re.MULTILINE)
GHERKIN_STEP_RE = re.compile(r"^\s*(Given|When|Then)\b", re.IGNORECASE | re.MULTILINE)
NUMBERED_RE = re.compile(r"^\s*\d+\.\s+\S")


class UsageError(Exception):
    pass


def norm(text):
    return re.sub(r"\s+", " ", str(text)).strip().lower()


class Entry:
    def __init__(self, heading, line, tags=None):
        self.line = line
        self.lines = []
        self.tags = list(tags or [])
        self.section = None
        label = LABEL_RE.match(LINK_RE.sub(r"\1", heading))
        if label:
            self.action = label.group(1).capitalize()
            self.key = label.group(2).strip()
            self.title = label.group(3).strip()
        else:
            self.action, self.key, self.title = None, None, heading.strip()

    @property
    def body(self):
        return "\n".join(self.lines).replace("**", "")


# ── reading cases.md ─────────────────────────────────────────────────────────────────────────────


def headings_outside_fences(lines):
    """(index, level, text) of every ## and ### heading that is not inside a code fence."""
    found, fenced = [], False
    for index, line in enumerate(lines):
        if FENCE_RE.match(line):
            fenced = not fenced
            continue
        match = None if fenced else HEADING_RE.match(line)
        if match:
            found.append((index, len(match.group(1)), match.group(2)))
    return found


def read_heading_entries(lines):
    """(entries, stray). Labelled `###` entries win, and an unlabelled `###` beside them is stray;
    else those under `## Cases`; else every `###`."""
    heads = headings_outside_fences(lines)
    entries, section = [], None
    for position, (index, level, text) in enumerate(heads):
        if level == 2:
            section = norm(text)
            continue
        end = heads[position + 1][0] if position + 1 < len(heads) else len(lines)
        entry = Entry(text, index + 1)
        entry.lines = lines[index + 1 : end]
        entry.section = section
        entries.append(entry)
    labelled = [entry for entry in entries if entry.action]
    if labelled:
        sections = {entry.section for entry in labelled}
        stray = [e for e in entries if not e.action and e.section in sections]
        return labelled, stray
    cases = [entry for entry in entries if entry.section in ("cases", "test cases", "scenarios")]
    return cases or entries, []


def read_gherkin_entries(lines):
    """One entry per Scenario; a tag line belongs to the Scenario (or Feature) right under it."""
    entries, pending, feature_tags, current = [], [], [], None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if TAG_LINE_RE.match(line):
            pending += [tag[1:] for tag in stripped.split()]
            continue
        scenario = SCENARIO_RE.match(line)
        if scenario:
            current = Entry(scenario.group(1), index + 1, feature_tags + pending)
            entries.append(current)
            pending = []
            continue
        if FEATURE_RE.match(line):
            feature_tags, pending = pending, []
            continue
        if stripped and pending and current is not None:
            current.tags += pending
            pending = []
        if current is not None:
            current.lines.append(line)
    return entries


def read_entries(text):
    """(entries, stray headings, how the file was read)."""
    lines = text.splitlines()
    entries, stray = read_heading_entries(lines)
    if entries:
        for entry in entries:
            for line in entry.lines:
                if TAG_LINE_RE.match(line):
                    entry.tags += [tag[1:] for tag in line.split()]
        return entries, stray, "headings"
    return read_gherkin_entries(lines), [], "gherkin"


def covers_of(entry, criteria):
    """(criteria the entry covers, tokens it names that are not criteria)."""
    by_norm = {norm(c): c for c in criteria}
    covered, unknown = [], []
    for match in COVERS_RE.finditer(entry.body):
        for token in re.split(r"[,;]", match.group(1)):
            token = token.strip().strip(".`")
            if not token:
                continue
            if norm(token) in by_norm:
                covered.append(by_norm[norm(token)])
            else:
                unknown.append(token)
    for tag in entry.tags:
        bare = re.sub(r"^covers[:=_-]?", "", tag, flags=re.IGNORECASE)
        if norm(bare) in by_norm:
            covered.append(by_norm[norm(bare)])
    return sorted(set(covered), key=criteria.index), unknown


def is_negative(entry, settings):
    kind = KIND_RE.match(entry.title)
    kinds = {norm(k) for k in settings["negative_title_kinds"]}
    if kind and norm(kind.group(1)) in kinds:
        return True
    words = [norm(w) for w in settings["negative_test_type_words"]]
    for test_type in TEST_TYPE_RE.findall(entry.body):
        if any(word in norm(test_type) for word in words):
            return True
    tags = {norm(t) for t in settings["negative_tags"]}
    return any(norm(tag) in tags for tag in entry.tags)


def section_text(body, name):
    """The text of one `Name:` section of the default body, up to the next section."""
    names = "|".join(re.escape(n) for n in DEFAULT_SECTIONS)
    match = re.search(
        r"^\s*%s\s*:(.*?)(?=^\s*(?:%s)\s*:|\Z)" % (re.escape(name), names),
        body,
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    return match.group(1) if match else None


def numbered(text):
    return sum(1 for line in (text or "").splitlines() if NUMBERED_RE.match(line))


def lint_entry(entry, criteria, existing, changes, gherkin, name):
    """Format, Covers and Remarks traceability of one entry: what a worker maps into the tool."""
    where = "%s:%d: %s" % (name, entry.line, entry.key or entry.title[:60])
    body = entry.body
    problems = []
    if changes and entry.action in ("Update", "Delete") and norm(entry.key) not in existing:
        problems.append("%s: is not one of the existing cases the facts list" % where)
    if entry.action == "Delete":
        if not REASON_RE.search(body):
            problems.append("%s: a Delete with no `Reason:` line" % where)
        return problems
    covered, unknown = covers_of(entry, criteria)
    if not covered and not unknown:
        problems.append("%s: names no criterion (no `Covers:`)" % where)
    for token in unknown:
        problems.append("%s: covers `%s`, which is not one of the criteria" % (where, token))
    remarks = section_text(body, "Remarks")
    if entry.action == "Update":
        # In Remarks when the body has them; a body with none (a Gherkin one) says it anywhere.
        trace = r"Updates\s+%s\b" % re.escape(entry.key)
        held = (
            re.match(r"\s*" + trace, remarks, re.IGNORECASE)
            if remarks is not None
            else re.search(trace, body, re.IGNORECASE)
        )
        if not held:
            problems.append("%s: its Remarks do not start with `Updates %s:`" % (where, entry.key))
    if "Test Steps:" in body or "Expected Result:" in body:
        if entry.action and not KIND_RE.match(entry.title):
            problems.append("%s: the title does not open with `[Kind] - `" % where)
        missing = [section for section in DEFAULT_SECTIONS if section_text(body, section) is None]
        if missing:
            problems.append("%s: missing section(s) %s" % (where, ", ".join(missing)))
        steps = numbered(section_text(body, "Test Steps"))
        expected = numbered(section_text(body, "Expected Result"))
        if steps != expected:
            problems.append("%s: %d steps but %d expected results" % (where, steps, expected))
    elif gherkin or GHERKIN_STEP_RE.search(body):
        words = {word.lower() for word in GHERKIN_STEP_RE.findall(body)}
        absent = [word for word in ("Given", "When", "Then") if word.lower() not in words]
        if absent:
            problems.append("%s: a scenario with no %s step" % (where, " / ".join(absent)))
    if any(placeholder in body for placeholder in PLACEHOLDERS):
        if not (remarks and re.search(r"TBD|gap|suggested|needs confirmation", remarks, re.I)):
            problems.append("%s: a placeholder its Remarks do not flag" % where)
    return problems


def lint_file(entries, stray, facts, mode, read_as, name):
    existing = {norm(key) for key in facts["existing_cases"]}
    lint = []
    if not entries:
        lint.append("%s: no test case entry found" % name)
    for entry in stray:
        lint.append(
            "%s:%d: the heading \"%s\" is not `### <Action> · <Key> · [Kind] - title`"
            % (name, entry.line, entry.title[:80])
        )
    for entry in entries:
        lint += lint_entry(
            entry, facts["criteria"], existing, mode == "changes", read_as == "gherkin", name
        )
    keys, titles = {}, {}
    for entry in entries:
        if entry.key:
            keys.setdefault(norm(entry.key), []).append(entry)
        if entry.action != "Delete":
            titles.setdefault(norm(entry.title), []).append(entry)
    for same in keys.values():
        if len(same) > 1:
            lint.append(
                "%s:%d: the key %s is used %d times" % (name, same[1].line, same[0].key, len(same))
            )
    for same in titles.values():
        if len(same) > 1:
            lint.append(
                "%s:%d: the title \"%s\" is used %d times"
                % (name, same[1].line, same[0].title[:80], len(same))
            )
    updates = {norm(e.key) for e in entries if e.action == "Update"}
    for key in facts["expected_changes"]:
        if norm(key) not in updates:
            lint.append("facts: expected_changes names %s, which is not an Update in cases.md" % key)
    return lint


# ── reading the facts and the settings ──────────────────────────────────────────────────────────


def need(facts, key, kind):
    if key not in facts:
        raise UsageError("the facts file has no `%s`" % key)
    value = facts[key]
    if kind == "strings":
        if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
            raise UsageError("`%s` must be a list of non-empty strings" % key)
    elif kind == "object" and not isinstance(value, dict):
        raise UsageError("`%s` must be an object" % key)
    elif kind == "text" and not (isinstance(value, str) and value.strip()):
        raise UsageError("`%s` must be non-empty text" % key)
    elif kind == "bool" and not isinstance(value, bool):
        raise UsageError("`%s` must be true or false" % key)
    return value


def read_facts(path):
    try:
        facts = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise UsageError("cannot read the facts file %s: %s" % (path, error))
    if not isinstance(facts, dict):
        raise UsageError("the facts file must hold one JSON object")
    need(facts, "source", "text")
    need(facts, "version", "text")
    need(facts, "existing_cases_read", "bool")
    for key in (
        "criteria",
        "existing_cases",
        "unreadable",
        "code_conflicts",
        "expected_changes",
        "regression_high_impact",
    ):
        need(facts, key, "strings")
    interpretations = need(facts, "interpretations", "object")
    for criterion, readings in interpretations.items():
        if not isinstance(readings, list) or not all(isinstance(r, str) for r in readings):
            raise UsageError("`interpretations.%s` must be a list of strings" % criterion)
    sources = need(facts, "sources", "object")
    for key, value in sources.items():
        if key not in dict(SOURCES):
            raise UsageError("`sources.%s` is not one of %s" % (key, ", ".join(dict(SOURCES))))
        if not isinstance(value, bool):
            raise UsageError("`sources.%s` must be true or false" % key)
    if "ticket" not in facts:
        raise UsageError("the facts file has no `ticket` (null when the source is not a ticket)")
    ticket = facts["ticket"]
    if ticket is not None and not isinstance(ticket, dict):
        raise UsageError("`ticket` must be an object or null")
    for key in ("priority", "status", "critical_module"):
        value = (ticket or {}).get(key)
        if value is not None and (isinstance(value, bool) or not isinstance(value, (str, int))):
            raise UsageError("`ticket.%s` must be text or null" % key)
    labels = (ticket or {}).get("labels")
    if labels is not None and not (
        isinstance(labels, list) and all(isinstance(label, str) for label in labels)
    ):
        raise UsageError("`ticket.labels` must be a list of strings or null")
    overrides = facts.get("settings", [])
    if not isinstance(overrides, list):
        raise UsageError("`settings` must be a list of {name, value, source}")
    return facts


def apply_settings(overrides):
    """The settings in force, and one line per change: `<name>: <value> (<source>)`."""
    settings, changed = copy.deepcopy(SETTINGS), []
    for item in overrides:
        if not isinstance(item, dict) or set(item) != {"name", "value", "source"}:
            raise UsageError("each `settings` entry is exactly {name, value, source}")
        name, value, source = item["name"], item["value"], item["source"]
        if name not in SETTINGS:
            raise UsageError("`%s` is not a setting (one of %s)" % (name, ", ".join(SETTINGS)))
        if not (isinstance(source, str) and source.strip()):
            raise UsageError("the `%s` setting names no source" % name)
        default = SETTINGS[name]
        if isinstance(default, dict):
            if not isinstance(value, dict) or not value:
                raise UsageError("`%s` takes an object of %s" % (name, ", ".join(default)))
            for key, points in value.items():
                if key not in default:
                    raise UsageError("`%s.%s` is not one of %s" % (name, key, ", ".join(default)))
                if isinstance(points, bool) or not isinstance(points, int) or points < 0:
                    raise UsageError("`%s.%s` must be a whole number, 0 or more" % (name, key))
                settings[name][key] = points
            shown = ", ".join("%s %d" % (k.replace("_", " "), v) for k, v in value.items())
        elif isinstance(default, int):
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
                raise UsageError("`%s` must be a whole number from 0 to 100" % name)
            settings[name] = value
            shown = str(value)
        else:
            if not (
                isinstance(value, list) and value and all(isinstance(v, str) and v.strip() for v in value)
            ):
                raise UsageError("`%s` must be a list of non-empty strings" % name)
            settings[name] = list(value)
            shown = ", ".join(value)
        changed.append("%s: %s (%s)" % (name, shown, source.strip()))
    total = sum(settings["points"].values())
    if total != 100:
        raise UsageError("the points add up to %d, not 100" % total)
    if not 0 < settings["review_from"] < settings["ready_from"] <= 100:
        raise UsageError(
            "review_from (%d) must be above 0 and below ready_from (%d), at most 100"
            % (settings["review_from"], settings["ready_from"])
        )
    if not 0 < settings["sources_needed"] <= len(SOURCES):
        raise UsageError("sources_needed must be from 1 to %d" % len(SOURCES))
    return settings, changed


# ── the tag ──────────────────────────────────────────────────────────────────────────────────────


def hard_triggers(facts, entries, settings):
    ticket = facts["ticket"] or {}
    fired = {PO: [], RISK: [], BLOCKED: []}
    for conflict in facts["code_conflicts"]:
        fired[PO].append("the code or its tests disagree with the requirement: %s" % conflict)
    for entry in entries:
        if entry.action == "Delete":
            fired[PO].append("retires the existing case %s" % entry.key)
    for key in facts["expected_changes"]:
        fired[PO].append("changes the expected result of the existing case %s" % key)
    priority = ticket.get("priority")
    if priority is not None and norm(priority) in {norm(p) for p in settings["high_priorities"]}:
        fired[RISK].append("the ticket's priority is %s" % priority)
    risk_labels = {norm(label) for label in settings["risk_labels"]}
    for label in ticket.get("labels") or []:
        if norm(label) in risk_labels:
            fired[RISK].append("the ticket carries the label %s" % label)
    module = ticket.get("critical_module")
    if isinstance(module, str) and module.strip():
        fired[RISK].append("the change touches a critical module: %s" % module.strip())
    for item in facts["regression_high_impact"]:
        fired[RISK].append("a high-impact regression item: %s" % item)
    for item in facts["unreadable"]:
        fired[BLOCKED].append("could not be read: %s" % item)
    return [(tag, reasons) for tag, reasons in fired.items() if reasons]


def count_points(facts, entries, mode, settings, most):
    """The asymmetric count rule: a drop trips it early, a rise only from a larger share."""
    existing = {norm(key) for key in facts["existing_cases"]}
    if mode == "changes":
        after = set(existing)
        after |= {norm(e.key) for e in entries if e.action in ("Add", "Update")}
        after -= {norm(e.key) for e in entries if e.action == "Delete"}
        new = len(after)
    else:
        new = sum(1 for e in entries if e.action != "Delete")
    old = len(existing)
    if not facts["existing_cases_read"]:
        return 0, "the existing cases could not be read, so the count cannot be compared", old, new
    if old == 0:
        return most, "first generation: no existing case found (%d scenarios)" % new, old, new
    pct = round((new - old) * 100.0 / old, 1)
    line = "%d -> %d scenarios (%+.1f%%)" % (old, new, pct)
    drop, rise = settings["count_drop_pct"], settings["count_rise_pct"]
    if (old - new) * 100 >= drop * old:
        return 0, line + ": a drop of %d%% or more may be lost coverage" % drop, old, new
    if (new - old) * 100 >= rise * old:
        return 0, line + ": a rise of %d%% or more may be duplicates" % rise, old, new
    return most, line + ": stable", old, new


def score(facts, entries, mode, lint, settings):
    points = settings["points"]
    criteria = facts["criteria"]
    cases = [entry for entry in entries if entry.action != "Delete"]
    covered_by = {criterion: [] for criterion in criteria}
    for entry in cases:
        for criterion in covers_of(entry, criteria)[0]:
            covered_by[criterion].append(entry)
    rows = {}

    most = points["coverage"]
    uncovered = [c for c in criteria if not covered_by[c]]
    if not criteria:
        rows["coverage"] = (0, most, "the facts list no criteria, so coverage cannot be checked")
    elif uncovered:
        rows["coverage"] = (0, most, "no case covers %s" % ", ".join(uncovered))
    else:
        rows["coverage"] = (most, most, "%d of %d criteria have a case" % (len(criteria), len(criteria)))

    most = points["one_reading"]
    diverging = []
    for criterion, readings in facts["interpretations"].items():
        distinct = []
        for reading in readings:
            if reading.strip() and norm(reading) not in [norm(d) for d in distinct]:
                distinct.append(reading.strip())
        if len(distinct) >= 2:
            diverging.append("%s, %s" % (criterion, " or ".join('"%s"' % d for d in distinct)))
    if diverging:
        rows["one_reading"] = (0, most, "; ".join(diverging))
    else:
        rows["one_reading"] = (most, most, "no criterion is open to two readings")

    most = points["negative_cases"]
    with_cases = [c for c in criteria if covered_by[c]]
    happy_only = [
        c for c in with_cases if not any(is_negative(e, settings) for e in covered_by[c])
    ]
    if not with_cases:
        rows["negative_cases"] = (0, most, "no criterion has a case")
    elif happy_only:
        rows["negative_cases"] = (0, most, "no negative case for %s" % ", ".join(happy_only))
    else:
        rows["negative_cases"] = (most, most, "every covered criterion has a negative case")

    got, line, old, new = count_points(facts, entries, mode, settings, points["stable_count"])
    rows["stable_count"] = (got, points["stable_count"], line)

    most = points["sources"]
    ticket = facts["ticket"] or {}
    in_progress = norm(ticket.get("status") or "") in {
        norm(s) for s in settings["in_progress_statuses"]
    }
    present = [key for key, _ in SOURCES if facts["sources"].get(key) is True]
    excused = in_progress and "unit_tests" not in present
    have = len(present) + (1 if excused else 0)
    labels = dict(SOURCES)
    detail = "%d of %d read (%s)" % (have, len(SOURCES), ", ".join(labels[k] for k in present) or "none")
    missing = [label for key, label in SOURCES if key not in present]
    if missing:
        detail += "; not read: %s%s" % (
            ", ".join(missing),
            " (unit tests count as read while the ticket is in progress)" if excused else "",
        )
    needed = settings["sources_needed"]
    rows["sources"] = (most if have >= needed else 0, most, detail)

    most = points["format"]
    if lint:
        rows["format"] = (0, most, "%d lint finding(s), listed under Lint" % len(lint))
    else:
        rows["format"] = (most, most, "format, Covers and Remarks traceability hold")
    return [(label, rows[key]) for key, label in CRITERIA], {"existing": old, "after": new}


def decide(triggers, total, settings):
    if triggers:
        return [tag for tag, _ in triggers]
    if total >= settings["ready_from"]:
        return [READY]
    return [REVIEW] if total >= settings["review_from"] else [REWORK]


# ── the record ───────────────────────────────────────────────────────────────────────────────────


def record_text(facts, tags, total, triggers, rows, lint, changed):
    who = "; ".join("%s: %s" % (ACTIONS[t][0], ACTIONS[t][1]) for t in tags)
    apply = "; ".join(ACTIONS[t][2] for t in tags)
    out = [
        "# Checkpoint · %s · %s" % (facts["source"].strip(), facts["version"].strip()),
        "- Tag: %s" % ", ".join(tags),
        "- tgq_score: %d/100" % total,
        "- Who acts: %s" % who,
        "- Apply: %s" % apply,
        "",
        "## Hard triggers",
    ]
    if triggers:
        out += ["- %s: %s" % (tag, reason) for tag, reasons in triggers for reason in reasons]
    else:
        out.append("None.")
    out += ["", "## Score"]
    if triggers:
        out.append("Recorded for calibration: the hard triggers decide.")
    out += ["- %s %d/%d: %s" % (label, got, most, detail) for label, (got, most, detail) in rows]
    out += ["", "## Lint"]
    out += ["- %s" % problem for problem in lint] if lint else ["None."]
    out += ["", "## Settings"]
    out += ["- %s" % line for line in changed] if changed else ["The skill's defaults."]
    return "\n".join(out) + "\n"


def write(path, text, what):
    try:
        Path(path).write_text(text, encoding="utf-8")
    except OSError as error:
        raise UsageError("cannot write the %s %s: %s" % (what, path, error))


def parse_args(argv):
    args, options = list(argv), {}
    for flag in ("--record", "--json"):
        if flag in args:
            at = args.index(flag)
            if at + 1 >= len(args):
                raise UsageError("%s needs a file" % flag)
            options[flag] = args[at + 1]
            del args[at : at + 2]
    if len(args) != 2 or "--record" not in options:
        raise UsageError(
            "usage: checkpoint.py <cases.md> <facts.json> --record <checkpoint.md> [--json <file>]"
        )
    return args[0], args[1], options["--record"], options.get("--json")


def main(argv):
    cases_path, facts_path, record_path, json_path = parse_args(argv)
    try:
        text = Path(cases_path).read_text(encoding="utf-8")
    except OSError as error:
        raise UsageError("cannot read %s: %s" % (cases_path, error))
    facts = read_facts(facts_path)
    settings, changed = apply_settings(facts.get("settings", []))

    name = Path(cases_path).name
    entries, stray, read_as = read_entries(text)
    # Labelled entries are changes to the existing set; unlabelled ones are the whole set.
    mode = "changes" if any(entry.action for entry in entries) else "whole"
    lint = lint_file(entries, stray, facts, mode, read_as, name)
    triggers = hard_triggers(facts, entries, settings)
    rows, counts = score(facts, entries, mode, lint, settings)
    total = sum(got for _, (got, _, _) in rows)
    tags = decide(triggers, total, settings)
    proceed = tags == [READY]

    kinds = {}
    for entry in entries:
        kinds[entry.action or "Case"] = kinds.get(entry.action or "Case", 0) + 1
    shape = ", ".join("%d %s" % (n, kind) for kind, n in kinds.items()) or "none"
    print("CHECKPOINT %s: %d entries (%s), read as %s" % (cases_path, len(entries), shape, read_as))
    record = record_text(facts, tags, total, triggers, rows, lint, changed)
    write(record_path, record, "record")
    print(record, end="")
    print("RECORD %s" % record_path)
    print(
        "RESULT: %s (%s · tgq_score %d/100)"
        % ("READY" if proceed else "PAUSED", ", ".join(tags), total)
    )

    if json_path:
        data = {
            "checkpoint": 1,
            "source": facts["source"],
            "version": facts["version"],
            "tags": tags,
            "decision": "proceed" if proceed else "pause",
            "tgq_score": total,
            "hard_triggers": [{"tag": t, "reasons": r} for t, r in triggers],
            "criteria": [
                {"name": label, "points": got, "max": most, "detail": detail}
                for label, (got, most, detail) in rows
            ],
            "lint": lint,
            "actions": [{"tag": t, "who": ACTIONS[t][0], "action": ACTIONS[t][1]} for t in tags],
            "scenarios": counts,
            "settings": changed,
        }
        write(json_path, json.dumps(data, indent=2) + "\n", "JSON file")
    return 0 if proceed else 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except UsageError as error:
        print("checkpoint: %s" % error, file=sys.stderr)
        sys.exit(2)
