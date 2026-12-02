"""python3 test_checkpoint.py — offline checks of checkpoint.py against synthetic case files."""
import contextlib
import io
import json
import tempfile
from pathlib import Path

import checkpoint

SECTIONS = """**Precondition:** A completed payment exists, made 12 days ago.

**Test Data:** Payment total = $120.00; refund amount = $40.00.

**Test Steps:**
1. Open the payment and choose Refund.
2. Enter the refund amount and confirm.

**Expected Result:**
1. The refund form opens with the payment total shown.
2. The refund is accepted and the payment shows "Partially refunded".

**Remarks:** {remarks}

**Test Type:** {test_type}

**SFDIPOT Category:** Function · Data

**Mapping:** PAY-1428 › {covers}

**Feature:** Refunds
"""


def case(action, key, title, covers, test_type="Functional / Positive", remarks="None"):
    meta = "Priority: High · Covers: %s · Technique: equivalence-partitioning" % covers
    body = SECTIONS.format(remarks=remarks, test_type=test_type, covers=covers)
    return "### %s · %s · %s\n%s\n\n%s" % (action, key, title, meta, body)


def cases_file(*entries):
    return "# Test cases · PAY-1428\n\n## Cases\n\n" + "\n".join(entries)


GOOD = cases_file(
    case("Add", "TC-01", "[Positive] - Partial refund within the window succeeds", "AC-1"),
    case("Add", "TC-02", "[Negative] - Refund above the payment total is refused", "AC-1",
         test_type="Functional / Negative"),
    case("Add", "TC-03", "[Positive] - Refund on day 30 succeeds", "AC-2"),
    case("Add", "TC-04", "[Boundary] - Refund on day 31 is refused", "AC-2",
         test_type="Negative / Boundary"),
)


def facts(**over):
    base = {
        "source": "PAY-1428",
        "version": "cases v1",
        "criteria": ["AC-1", "AC-2"],
        "existing_cases": [],
        "existing_cases_read": True,
        "ticket": {"priority": "Medium", "labels": ["refunds"], "status": "In Review",
                   "critical_module": None},
        "unreadable": [],
        "code_conflicts": [],
        "expected_changes": [],
        "regression_high_impact": [],
        "interpretations": {},
        "sources": {"requirement": True, "test_notes": True, "code": True, "unit_tests": True,
                    "e2e_tests": False},
    }
    base.update(over)
    return base


def run(text, fact_data):
    """(exit code, record, stdout) of one run on files in a temp folder."""
    with tempfile.TemporaryDirectory() as d:
        cases, data, record = Path(d, "cases.md"), Path(d, "facts.json"), Path(d, "checkpoint.md")
        cases.write_text(text, encoding="utf-8")
        data.write_text(json.dumps(fact_data), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = checkpoint.main([str(cases), str(data), "--record", str(record)])
        return code, record.read_text(encoding="utf-8"), out.getvalue()


def usage_error(text, fact_data):
    try:
        run(text, fact_data)
    except checkpoint.UsageError as error:
        return str(error)
    raise AssertionError("no usage error")


def test_clean_first_generation_is_ready_and_the_record_opens_as_a_pipeline_reads_it():
    code, record, out = run(GOOD, facts())
    assert code == 0
    assert record.splitlines()[:5] == [
        "# Checkpoint · PAY-1428 · cases v1",
        "- Tag: test-gen-ready",
        "- tgq_score: 100/100",
        "- Who acts: nobody: the run goes on; the confirmation before writing to the test tool "
        "still applies",
        "- Apply: may go on after the confirmation",
    ]
    assert "- a stable count 15/15: first generation" in record
    assert "## Settings\nThe skill's defaults." in record
    assert "RESULT: READY (test-gen-ready · tgq_score 100/100)" in out


def test_each_hard_trigger_pauses_whatever_the_score():
    delete = case("Add", "TC-05", "[Positive] - Refund to the card succeeds", "AC-1")
    text = GOOD + "\n" + delete + "\n### Delete · NN-T14 · [Positive] - Store credit\nReason: removed.\n"
    code, record, _ = run(text, facts(
        existing_cases=["NN-T14"],
        code_conflicts=["src/refund.ts:88 caps at $1,000; AC-3 says $500"],
        ticket={"priority": "High", "labels": ["Risk-High"], "status": "In Review",
                "critical_module": "payment"},
        unreadable=["pull request acme/web#412: 404"],
    ))
    assert code == 1
    tag_line = record.splitlines()[1]
    assert tag_line == "- Tag: po-adjustment, risk-escalation, blocked-access"
    for reason in ("retires the existing case NN-T14", "priority is High", "label Risk-High",
                   "critical module: payment", "could not be read: pull request"):
        assert reason in record, reason
    assert "Recorded for calibration: the hard triggers decide." in record


def test_an_update_that_changes_an_expected_result_is_po_adjustment():
    text = GOOD + "\n" + case("Update", "NN-T13", "[Positive] - Full refund succeeds", "AC-1",
                              remarks="Updates NN-T13: the window is now 30 days.")
    code, record, _ = run(text, facts(existing_cases=["NN-T13"], expected_changes=["NN-T13"]))
    assert code == 1
    assert "- po-adjustment: changes the expected result of the existing case NN-T13" in record


def entries_for(existing, adds=0, deletes=0):
    out = [checkpoint.Entry("Add · TC-%02d · [Positive] - x" % i, i) for i in range(adds)]
    out += [checkpoint.Entry("Delete · %s · [Positive] - x" % existing[i], i) for i in range(deletes)]
    return out


def test_the_count_rule_trips_early_on_a_drop_and_late_on_a_rise():
    settings = checkpoint.SETTINGS
    old = ["NN-T%d" % i for i in range(20)]
    for adds, deletes, scores in ((0, 2, False), (0, 1, True), (2, 0, True), (6, 0, False)):
        got = checkpoint.count_points(facts(existing_cases=old), entries_for(old, adds, deletes),
                                      "changes", settings, 15)[0]
        assert (got == 15) is scores, (adds, deletes)
    for size, adds, deletes in ((25, 0, 2), (10, 3, 0)):                      # exactly 8% and 30%
        exact = ["NN-T%d" % i for i in range(size)]
        assert checkpoint.count_points(facts(existing_cases=exact), entries_for(exact, adds, deletes),
                                       "changes", settings, 15)[0] == 0, size
    small = ["NN-T1", "NN-T2", "NN-T3"]
    assert checkpoint.count_points(facts(existing_cases=small), entries_for(small, 1), "changes",
                                   settings, 15)[0] == 0                      # 3 -> 4 is +33%


def test_existing_cases_that_could_not_be_read_do_not_score_the_count():
    got, line, _, _ = checkpoint.count_points(facts(existing_cases_read=False), [], "changes",
                                              checkpoint.SETTINGS, 15)
    assert got == 0 and "could not be read" in line


def test_negative_cases_by_title_kind_test_type_or_tag():
    settings = checkpoint.SETTINGS
    by_type = checkpoint.Entry("Add · TC-1 · [Boundary] - day 31", 1)
    by_type.lines = ["**Test Type:** Negative / Boundary"]
    assert checkpoint.is_negative(by_type, settings)
    boundary = checkpoint.Entry("Add · TC-2 · [Boundary] - day 30", 1)
    boundary.lines = ["**Test Type:** Functional / Boundary"]
    assert not checkpoint.is_negative(boundary, settings)
    assert checkpoint.is_negative(checkpoint.Entry("Add · TC-3 · [Security] - x", 1), settings)
    assert checkpoint.is_negative(checkpoint.Entry("refused", 1, tags=["negative"]), settings)


def test_a_criterion_with_only_happy_paths_loses_the_negative_points():
    text = cases_file(
        case("Add", "TC-01", "[Positive] - Partial refund succeeds", "AC-1"),
        case("Add", "TC-02", "[Negative] - Refund above the total is refused", "AC-1",
             test_type="Functional / Negative"),
        case("Add", "TC-03", "[Positive] - Refund on day 30 succeeds", "AC-2"),
    )
    code, record, _ = run(text, facts())
    assert "- negative cases 0/20: no negative case for AC-2" in record
    assert "- tgq_score: 80/100" in record and code == 0


def test_two_readings_of_a_criterion_cost_the_one_reading_points():
    _, record, _ = run(GOOD, facts(interpretations={
        "AC-1": ["the limit is per refund", "the limit is per day"],
        "AC-2": ["Thirty days", "thirty  days"],
    }))
    assert '- one reading 0/20: AC-1, "the limit is per refund" or "the limit is per day"' in record
    assert "AC-2" not in record.split("## Score")[1].split("\n")[2]


def test_unit_tests_count_as_read_while_the_ticket_is_in_progress():
    three = {"requirement": True, "test_notes": True, "code": True, "unit_tests": False,
             "e2e_tests": False}
    _, review, _ = run(GOOD, facts(sources=three))
    assert "- sources 0/10" in review
    _, progress, _ = run(GOOD, facts(sources=three, ticket={"status": "In Progress"}))
    assert "- sources 10/10: 4 of 5 read" in progress


def test_the_lint_names_each_broken_entry():
    text = cases_file(
        case("Add", "TC-01", "[Positive] - Partial refund succeeds", "AC-1"),
        case("Add", "TC-01", "[Positive] - Partial refund succeeds", "AC-9"),
        case("Add", "TC-02", "Refund with no kind", "AC-2"),
        case("Update", "NN-T13", "[Positive] - Full refund", "AC-1", remarks="the window changed"),
        case("Add", "TC-03", "[Positive] - Amount TBD", "AC-2",
             remarks="None").replace("$40.00", "<per AC — TBD>"),
        "### Add · TC-04 · [Positive] - no covers\n**Test Steps:**\n1. Do it.\n",
        "### Delete · NN-T14 · [Positive] - store credit\n",
        "### Notes about the run\nNot a case.\n",
    )
    _, record, _ = run(text, facts(existing_cases=["NN-T13"], expected_changes=["NN-T99"]))
    lint = record.split("## Lint")[1]
    for finding in (
        "the key TC-01 is used 2 times",
        "the title \"[Positive] - Partial refund succeeds\" is used 2 times",
        "covers `AC-9`, which is not one of the criteria",
        "TC-02: the title does not open with `[Kind] - `",
        "NN-T13: its Remarks do not start with `Updates NN-T13:`",
        "TC-03: a placeholder its Remarks do not flag",
        "TC-04: names no criterion (no `Covers:`)",
        "TC-04: missing section(s) Precondition",
        "TC-04: 1 steps but 0 expected results",
        "NN-T14: is not one of the existing cases the facts list",
        "NN-T14: a Delete with no `Reason:` line",
        "the heading \"Notes about the run\" is not",
        "expected_changes names NN-T99, which is not an Update",
    ):
        assert finding in lint, finding
    assert "- format 0/10" in record


def test_a_gherkin_file_is_read_by_scenario_and_its_tags():
    text = """Feature: Refunds

  @AC-1
  Scenario: Partial refund succeeds
    Given a payment made 12 days ago
    When the member refunds $40
    Then the payment shows "Partially refunded"

  @AC-1 @negative
  Scenario: Refund above the total is refused
    Given a payment of $120
    When the member refunds $200
"""
    _, record, out = run(text, facts(criteria=["AC-1"]))
    assert "read as gherkin" in out
    assert "a scenario with no Then step" in record
    assert "- negative cases 20/20" in record and "- coverage 25/25" in record


def test_a_rule_changes_a_setting_and_the_record_names_it():
    text = cases_file(
        case("Add", "TC-01", "[Positive] - Partial refund succeeds", "AC-1"),
        case("Add", "TC-02", "[Positive] - Refund on day 30 succeeds", "AC-2"),
    )
    three = {"requirement": True, "test_notes": True, "code": True, "unit_tests": False,
             "e2e_tests": False}
    code, record, _ = run(text, facts(sources=three))                         # no negative, 3 sources
    assert "- tgq_score: 70/100" in record and "- Tag: tester-review" in record and code == 1
    code, record, _ = run(text, facts(sources=three, settings=[
        {"name": "ready_from", "value": 75, "source": "team rule"},
        {"name": "points", "value": {"negative_cases": 15, "coverage": 30}, "source": "member"},
    ]))
    assert "- tgq_score: 75/100" in record and "- Tag: test-gen-ready" in record and code == 0
    assert "- ready_from: 75 (team rule)" in record
    assert "- points: negative cases 15, coverage 30 (member)" in record


def test_a_setting_that_breaks_the_scale_or_names_nothing_is_refused():
    assert "add up to 105" in usage_error(GOOD, facts(settings=[
        {"name": "points", "value": {"coverage": 30}, "source": "team rule"}]))
    assert "is not a setting" in usage_error(GOOD, facts(settings=[
        {"name": "ready", "value": 70, "source": "team rule"}]))
    assert "names no source" in usage_error(GOOD, facts(settings=[
        {"name": "ready_from", "value": 70, "source": " "}]))
    assert "below ready_from" in usage_error(GOOD, facts(settings=[
        {"name": "review_from", "value": 90, "source": "team rule"}]))


def test_a_missing_or_mistyped_fact_is_a_usage_error():
    broken = facts()
    del broken["existing_cases_read"]
    assert "no `existing_cases_read`" in usage_error(GOOD, broken)
    assert "`sources.docs` is not one of" in usage_error(GOOD, facts(sources={"docs": True}))
    assert "`ticket` must be an object or null" in usage_error(GOOD, facts(ticket="PAY-1428"))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
