---
name: velox-test-generation-checkpoint
description: "Quality checkpoint for the test cases Velox's test-generation skill writes. From cases.md and the facts of the run, scripts/checkpoint.py gives the tag that says whether a person must look before the cases are relied on, and who: a hard trigger (po-adjustment, risk-escalation, blocked-access), else a 0-100 tgq_score banded into test-gen-ready, tester-review or test-gen-rework, written to checkpoint.md. Every threshold is a setting a rule can change. Use when a team rule names it for test generation (right after cases.md is written, before its review), or when the member asks whether generated test cases are ready to rely on or to write into the test tool."
metadata:
  version: "0.1.0"
---

# The checkpoint: must a person look at these cases, and who

Nothing in `test-generation` calls this skill: a team rule does. Loaded, it adds one step to that
skill's step 2 (Test cases), and everything else there stands. Work it through on every version of
the case file (`cases v1`, `cases v2`, …): after you have written `cases.md` and checked it against
the rules its format keeps, before you share it and ask its Cases review.

The tag comes from `scripts/checkpoint.py`, never from your own reading of your cases: a model
grading its own work grades it well. You write down what the run read (the facts file); the script
counts the case file, scores, lints, picks the tag and writes the record.

A file named here without a skill (`criteria.md`, `case-file.md`…) is one of `test-generation`'s
references (`read_skill_file`, skillId `test-generation`).

## Who decides: every setting is a default

The settings below are defaults. What your instructions already carry (the member in this chat,
the rules, memory, the project's own instructions) replaces the setting it names, and only that
one: "checkpoint: test-gen-ready from 70", "risk-escalation also for the label `audit`",
"sources: 3 of 5 is enough". Put each such change in the facts file's `settings`, with its source;
the record lists it. Never change one yourself to reach a tag.

A team that wants its own checkpoint copies this skill under another id, edits it, and points its
rule at that id instead ("For the test-generation checkpoint, load `acme-checkpoint`"). A
replacement keeps the two things other steps read ("What a replacement keeps").

## The settings

| Setting | Name in `settings` | Default |
| --- | --- | --- |
| Points | `points` (any of `coverage`, `one_reading`, `negative_cases`, `stable_count`, `sources`, `format`; 100 in all) | 25, 20, 20, 15, 10, 10 |
| Bands | `ready_from`, `review_from` | `test-gen-ready` 80 and up, `tester-review` 60–79, `test-gen-rework` under 60 |
| Count rule | `count_drop_pct`, `count_rise_pct` | trips on a drop of 8% or more, or a rise of 30% or more |
| Sources | `sources_needed`, `in_progress_statuses` | 4 of the 5 read; unit tests count as read while the ticket is In Progress, In Development or Active |
| High priority | `high_priorities` | Highest, High, Critical, Blocker, Urgent, P0, P1, 1 |
| Risk label | `risk_labels` | `risk-high` |
| Critical modules | (yours to judge: `ticket.critical_module`) | payment, billing, authentication, authorization, personal or health data |
| Negative case | `negative_title_kinds`, `negative_test_type_words`, `negative_tags` | title kind `[Negative]` or `[Security]`; a Test Type naming Negative, Error or Security; a tag such as `@negative` |

## What the script decides

**Hard triggers** come first. Each is a requirement defect, a risk or an access problem, not
something a score should average out, so any one pauses the run whatever the score:

| Tag | Fires when | Who acts | What they do |
| --- | --- | --- | --- |
| `po-adjustment` | a `code_conflicts` line; a Delete entry; an `expected_changes` key | PO/BA + dev | resolve the mismatch first; test generation stays paused until the ticket or its criteria are corrected |
| `risk-escalation` | a High priority; a Risk label; a `critical_module`; a `regression_high_impact` item | a tester + a lead/PM sign-off | inspect as for `tester-review`, then a second reviewer signs off |
| `blocked-access` | an `unreadable` item | whoever owns the permissions | fix the access and run again |

**Otherwise `tgq_score`** (0–100) decides, by the Bands. Each criterion scores all its points or
none, so the score is a sum of those points (with the defaults: 70, 75, 80…, never 72). With a hard
trigger it is still computed, for calibration.

| Criterion | It scores when |
| --- | --- |
| coverage | every criterion of `criteria` is in the `Covers` of an Add or an Update |
| one reading | no criterion in `interpretations` has two readings |
| negative cases | every criterion a case covers has a Negative case (the setting) |
| a stable count | the count rule does not trip: old is `existing_cases`, new is what stays after this version (the old ones plus each Add, minus the Deletes). A drop trips early because a missed case is hard to see by eye; a rise is usually new edge cases. None found: a first generation, it scores; not read: it does not |
| sources | the Sources setting is met |
| format | the lint finds nothing: each heading `### <Action> · <Key> · [Kind] - title`, no key or title twice, an Update or Delete key among the existing cases, a Delete's `Reason:`, each `Covers` naming a criterion, an Update's Remarks opening `Updates <key>:`, every section of the body (`case-file.md`) with as many steps as expected results, Given/When/Then in a Gherkin body, and every `<per AC — TBD>` explained in Remarks |

## The facts file

Write `test-cases/<source>/checkpoint-facts.json` with your file tools. Every key but `settings`
is required: an empty list or `null` when there is nothing. Each value is something you read,
copied as you read it; the script decides what it means.

```json
{
  "source": "PAY-1428",
  "version": "cases v1",
  "criteria": ["AC-1", "AC-2", "AC-3"],
  "existing_cases": ["NN-T13", "NN-T14"],
  "existing_cases_read": true,
  "ticket": { "priority": "High", "labels": ["refunds"], "status": "In Progress", "critical_module": "payment" },
  "unreadable": ["pull request acme/web#412: 404 through the GitHub connector"],
  "code_conflicts": ["src/refund.ts:88 @ 1a2b3c caps a refund at $1,000; AC-3 says $500"],
  "expected_changes": ["NN-T13"],
  "regression_high_impact": [],
  "interpretations": { "AC-3": ["the limit is per refund", "the limit is per day"] },
  "sources": { "requirement": true, "test_notes": false, "code": true, "unit_tests": true, "e2e_tests": false },
  "settings": [{ "name": "ready_from", "value": 70, "source": "team rule" }]
}
```

- `source`, `version`: the requirement's key (the folder name for a spec or a text) and this
  version of the case file, as its Cases review names it.
- `criteria`: every criterion id, spelled as the cases' `Covers` spell it (`criteria.md`), gaps
  included: a gap is a criterion with no case, and the score says so.
- `existing_cases`: the key of every existing case of this requirement you read
  (`existing-cases.md`), the tool's and the `TC-` labels of an earlier run's files; `[]` when you
  read and found none. A file of the whole set (a team format with no `Add`, `Update`, `Delete`
  labels): the scenarios of its last version. `existing_cases_read`: false when they could not be
  read.
- `ticket`: the ticket's own priority, labels and status, as the tool returns them; `null` for a
  spec or a text, which fires none of them. `critical_module`: the area the change touches when it
  is a Critical module (the setting, or one a rule names), else `null`.
- `unreadable`: each important input you could not read, with why (not connected, 403, 404): a
  repository, a pull request, a related ticket the requirement links. A file skipped for a format
  you cannot read is not one.
- `code_conflicts`: each `Needs confirmation` line (`code-context.md`), answered or not: the
  ticket still says otherwise until someone corrects it.
- `expected_changes`: the key of each Update that changes what an existing case expects, not only
  its steps.
- `regression_high_impact`: each high-impact item of the Regression Checklist, when a rule has you
  write one (a flow in another repository or feature the change may break).
- `interpretations`: only a criterion that can still be taken two ways that would change a case's
  expected result, with each reading. One an answer, a rule or the Hub settled is not here. This
  is the one part that is your judgment.
- `sources`: whether you read each: `requirement`, `test_notes` (the dev's or the ticket's test
  notes), `code` (the pull request or commits), `unit_tests`, `e2e_tests` (the dev's end-to-end
  tests).
- `settings`: each setting your instructions changed: `name` (the table's), `value`, `source`
  ("team rule", "member", "memory", "project instructions").

## Run it

```
python3 -B <directory>/scripts/checkpoint.py test-cases/<source>/cases.md test-cases/<source>/checkpoint-facts.json --record test-cases/<source>/checkpoint.md
```

`<directory>` is the folder `load_skill` returned for this skill; on Windows use `python` or
`py -3` for `python3`. Velox may ask the member before it runs, because a team's skills sit in the
app's own data folder: that is expected. The script writes `checkpoint.md`, prints it, and ends
with `RESULT: READY` (exit 0) or `RESULT: PAUSED` (exit 1).

- Its result is the result. A lint finding is a case that would be written into the tool broken:
  fix `cases.md` and run it again. Never change a fact to move the tag.
- Exit 2 names a fact or a setting that is missing or wrong: fix the facts file and run again.
- Python missing, or the command refused: the checkpoint is "not run", which is never
  `test-gen-ready`. Write `checkpoint.md` yourself with `- Tag: not run`, `- tgq_score: not
  computed`, `- Who acts: the tester`, `- Apply: paused: the checkpoint did not run`, and why.

Share `checkpoint.md` with the case file.

## What the tag changes

**Someone here.** Nothing is decided for the member. The reply that shares the case file names the
tag, each hard trigger, and each criterion that lost points. The Cases review question carries the
tag after the counts: "`PAY-1428 · cases v1`: 14 test cases written. Checkpoint: tester-review
(70/100). Is `cases.md` ok?"; a hard trigger says who must act there ("Checkpoint: po-adjustment,
needs PO/BA + dev"). Their answer decides, as always, and the swarm card is still the apply
confirmation.

**Nobody here.** Only `test-gen-ready` goes on to Apply, and only as `test-generation`'s "Nobody is
here" allows: this skill never lets a run apply by itself. Any other tag, `not run` included:
nothing is written, the case file is the result, and the report opens with the tag, who acts and
what they do.

**The report**, always: the tag, the score, each criterion that lost points, each hard trigger,
who acts and what, and whether the apply went on or is paused.

## What a replacement keeps

A skill a rule names in this one's place may change every setting and every rule, and add tags of
its own, but keeps:
- the record at `test-cases/<source>/checkpoint.md`, opening with the `- Tag:`, `- tgq_score:`,
  `- Who acts:` and `- Apply:` lines: a pipeline reads them;
- `test-gen-ready` as the one tag that lets an unattended run apply, meaning nobody needs to look;
  any other tag pauses it.
