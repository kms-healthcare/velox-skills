---
name: velox-test-generation-checkpoint
description: "Quality checkpoint for the test cases Velox's test-generation skill writes: it classifies a version of cases.md as needing a person or not, and says who. Read by meaning, in whatever language the cases, the ticket and the code are written: a hard trigger (po-adjustment, risk-escalation, blocked-access), else a 0-100 tgq_score banded into test-gen-ready, tester-review or test-gen-rework, recorded in checkpoint.md with the cases that earn each point. Every threshold is a setting a rule can change. Use when a team rule names it for test generation (right after cases.md is written, before its review), or when the member asks whether generated test cases are ready to rely on or to write into the test tool."
metadata:
  version: "0.1.0"
---

# The checkpoint: must a person look at these cases, and who

Nothing in `test-generation` calls this skill: a team rule does. Loaded, it adds one step to that
skill's step 2 (Test cases), and everything else there stands. Work it through on every version of
the case file (`cases v1`, `cases v2`, …): after you have written `cases.md` and checked it against
the rules its format keeps, before you share it and ask its Cases review.

The tag is about the cases, not about the apply: work it through also when no review or no apply
follows (the member asked for the files only, a review was waived, nobody is here). And it grades
the file as written: the case file's write returns first, and the checkpoint and its record are a
later call, never beside that write in one message.

**Classify by reading, never by matching words.** The cases, the ticket and the code may be in any
language and any format. What a case does decides what it is, not its title, a tag or a keyword;
a name the tool returns (a priority, a status) counts by what it means, whatever its language.

Work in this order, by these rules and the settings, never by feel: the tag says whether YOUR
cases need a person, so a rule you bend is a review nobody does. A point is scored only when you
can name the case that earns it: in doubt it is not, and the record says what the doubt is.

A file named here without a skill (`criteria.md`, `case-file.md`…) is one of `test-generation`'s
references (`read_skill_file`, skillId `test-generation`).

## Who decides: every setting is a default

The settings below are defaults. What your instructions already carry (the member in this chat,
the rules, memory, the project's own instructions) replaces the setting it names, and only that
one: "checkpoint: test-gen-ready from 70", "risk-escalation also for the pricing module",
"sources: 3 of 5 is enough". The record says which source changed which setting. Never change one
yourself to reach a tag.

A team that wants its own checkpoint copies this skill under another id, edits it, and points its
rule at that id instead ("For the test-generation checkpoint, load `acme-checkpoint`"). A
replacement keeps the two things other steps read ("What a replacement keeps").

## The settings

| Setting | Default |
| --- | --- |
| Points | coverage 25, one reading 20, negative cases 20, a stable count 15, sources 10, format 10 (100 in all) |
| Scoring | by share: a criterion scores its points × its items that pass ÷ all its items, the remainder dropped (2 of 3 is 25 × 2 ÷ 3 = 16); a stable count scores all its points or none |
| Bands | `test-gen-ready` 80 and up, `tester-review` 60–79, `test-gen-rework` under 60 |
| Count rule | trips on a drop of 8% or more, or a rise of 30% or more |
| Sources | 4 of the 5 read; unit tests count as read while the ticket's status means the work is still in progress (In Progress, In Development, Active, or the same in its language) |
| High priority | the top two ranks of the ticket's priority scheme (Highest and High), or a name of that rank (Critical, Blocker, Urgent, P0, P1), in whatever language the tool returns it |
| Risk label | `risk-high` (a label is an identifier: as written) |
| Critical modules | payment, billing, authentication, authorization, personal or health data |
| Negative case | a case whose expected result is a refusal, an error or a blocked misuse, by what its steps and expected result do, whatever its title kind, Test Type, tag or language |

## 1. The hard triggers

Each is a requirement defect, a risk or an access problem, not something a score should average
out: any one pauses the run, whatever the score. Check all three, and give each its line in the
record with what you checked: a bare "None" is not a check. Several can fire together.

| Tag | Fires when | Who acts | What they do |
| --- | --- | --- | --- |
| `po-adjustment` | a `Needs confirmation` line (`code-context.md`): the code or the dev's tests disagree with the requirement, answered or not, since the ticket says otherwise until someone corrects it; a Delete entry; an Update that changes what an existing case expects, not only its steps | PO/BA + dev | resolve the mismatch first; test generation stays paused until the ticket or its criteria are corrected |
| `risk-escalation` | the ticket's priority is a High priority (the setting); it carries the Risk label; the requirement or the change is about a Critical module (the setting), by what it does (money paid, charged or refunded, signing in, who may do what, personal or health data), whatever words or language name it; a high-impact item of the Regression Checklist, when a rule has you write one (a flow in another repository or feature the change may break) | a tester + a lead/PM sign-off | inspect as for `tester-review`, then a second reviewer signs off |
| `blocked-access` | an important input could not be read (not connected, 403, 404): a repository, a pull request, a related ticket the requirement links. A file skipped for a format you cannot read is not one | whoever owns the permissions | fix the access and run again |

Priority, labels and status are the ticket's own, as the tool returns them: a spec or a pasted
text has none, so those three fire nothing there. What a requirement is about is in every source,
a pasted one too.

## 2. The score

`tgq_score`, 0–100. Compute it every time: with a hard trigger it is recorded for calibration and
decides nothing.

A criterion has items, and scores its points (the Points setting) by the share of them that pass
(the Scoring setting): points × passing ÷ all, the remainder dropped. With 3 criteria and 2 of
them covered, coverage is 25 × 2 ÷ 3 = 16. Count the items first, then divide, in the shell when
you have one: a score is never a number you judge, and its line gives the count it comes from
(`16/25 (2 of 3)`). A criterion with nothing to count scores 0 and its line says so.

| Criterion | Its items | An item passes when |
| --- | --- | --- |
| coverage | each criterion (`criteria.md`, gaps included) | at least one Add or Update has steps and an expected result that exercise it. `Covers` is the case's claim: a case that names a criterion and never exercises it does not count. A criterion exercised only on its success side still passes here: its missing refusal is the negative-cases criterion's loss, and one gap costs one criterion, never two |
| one reading | each criterion | it cannot still be taken two ways that would change an expected result. Name each one that can, with its readings. One an answer, a rule or the Hub settled passes. A case that hedges names a second reading, and its criterion does not pass: an expected result that holds only if the system counts one way, a value its Remarks call assumed, a note that another rule would change the result. A criterion with no case is judged here on its own words: its missing case costs coverage only |
| negative cases | each criterion a case covers | it has a Negative case (the setting); the line says what each one refuses, in a few of the case's own words. A boundary value that succeeds is not one. A criterion that seems to have nothing to refuse still has none: it does not pass and the line says so. A criterion with no case is not an item here: it costs coverage only |
| a stable count | none: all its points or none | the count rule below does not trip |
| sources | each source the Sources setting asks for (4 by default) | it was read, among these 5: the requirement, the test notes (the dev's or the ticket's), the code (the pull request or commits), the unit tests, the dev's end-to-end tests. A source read beyond what the setting asks adds nothing |
| format | each entry of the case file | the lint below finds nothing in it (a key or a title used twice: both entries) |

**The total.** Work the six lines first, then add them, then read the band: the record is written
in that order, its result last. It keeps the sum as it was added
(`- total: 16 + 13 + 10 + 15 + 7 + 10 = 71`), and its `- tgq_score:` and `- Tag:` lines are copied
from that sum. A tag the record's own lines do not add up to is a wrong tag, also when the sum
feels generous for what was read: the worry goes in your reply, and a team that wants a criterion
to weigh more changes the Points setting.

**The count rule.** Count the entries the way Apply cuts the file, never by eye. Old: the existing
cases of this requirement you read (`existing-cases.md`), in the tool and in an earlier run's
files. New: what stays after this version, the old ones plus each Add not among them, minus the
Deletes (a file of the whole set, with no Add, Update, Delete actions: its scenarios). Nothing to
compare with is a first generation, and it scores: existing cases read and none found, no test
tool connected, or a fresh set the member asked for. Existing cases that are there and could not
be read (the tool refused, the read failed): it does not, and you say why. Otherwise it trips on a
drop of 8% or more, `(old − new) × 100 ≥ 8 × old`, or a rise of 30% or more, `(new − old) × 100 ≥
30 × old` (the Count rule setting's 8 and 30). A shrinking set is the dangerous direction (a
missed case is hard to see by eye), so it trips early; a rise is usually new edge cases. 20 → 18
trips, 20 → 19 and 20 → 22 do not, 20 → 26 trips; a small set trips on one Add (3 → 4 is +33%).

**The lint**, against the format in force (`case-file.md`'s, or the team's own, with its own
section names and language). Each of these is a finding:
- a heading that is not the format's (`### <Action> · <Key> · [Kind] - title` by default); a key
  used twice; two Add or Update entries with the same title;
- an Update or a Delete whose key is not an existing case's; a Delete that gives no reason;
- an Add or an Update that names no criterion it covers, or one that is not on the list, or one
  its body does not bear out;
- an Update whose Remarks do not say first what it updates (`Updates <key>:` by default);
- a missing section of the body, or steps and expected results counted differently; a Gherkin
  body without each of Given, When and Then;
- a title kind that contradicts what the case does (a Negative whose expected result is a success,
  a Positive whose expected result is a refusal);
- a `<per AC — TBD>` or `<heuristic — needs confirmation>` its Remarks do not explain.

A finding is a case that would be written into the tool broken: fix the case file and work the
checkpoint again on that version. Never move a fact to move the tag.

## 3. The tag

| Tag | When | Who acts | What they do |
| --- | --- | --- | --- |
| each hard trigger that fired | any fired | as its row above says | as its row says; the run is paused |
| `test-gen-ready` | none fired, score in its band (the Bands setting) | nobody | the run goes on; the confirmation before writing to the tool still applies |
| `tester-review` | none fired, score in its band | the tester | resolve the ambiguity (confirm a reading, fill a mapping gap), then confirm; no ticket edit needed |
| `test-gen-rework` | none fired, score in its band | the tester | reject the cases and ask for them to be generated again against the gaps the score names, not edited one by one |

## The record: checkpoint.md

Write `test-cases/<source>/checkpoint.md` with your file tools, over the last version's, and share
it with the case file. Its sections are in the order you work them and the result is the last
one, so the tag is written after the lines it is read from. The title and the four lines under
`## Result` keep these words exactly, in English whatever the cases' language, so a pipeline can
read the tag; the reasons are in the language you speak with the member. Each score line gives
its count and names the cases that earn or lose it, so a reviewer can check the tag from the
record alone:

```markdown
# Checkpoint · ROOM-214 · cases v1

## Hard triggers
- po-adjustment: no. No `Needs confirmation` line, no Delete, no Update of an expected result
- risk-escalation: no. Priority Medium, no `risk-high` label, about booking a meeting room: not a Critical module
- blocked-access: no. The ticket and its pull request were both read

## Score
- coverage 16/25 (2 of 3): AC-1 TC-01, TC-02 · AC-2 TC-03, TC-04 · AC-3 no case
- one reading 13/20 (2 of 3): AC-3, "a booking that ends when another starts overlaps it" or "it does not"
- negative cases 10/20 (1 of 2 covered): AC-1 TC-02 (an end time before the start is refused) · AC-2 none, TC-04 books exactly 4 hours and succeeds
- a stable count 15/15: first generation, no existing case found
- sources 7/10 (3 of the 4 asked): requirement, code, unit tests read; no test notes, no E2E tests
- format 10/10 (4 of 4 entries)
- total: 16 + 13 + 10 + 15 + 7 + 10 = 71

## Lint
None.

## Settings
The skill's defaults.

## Result
- Tag: tester-review
- tgq_score: 71/100
- Who acts: the tester: confirm how AC-3 is read and fill its case, then confirm the cases
- Apply: paused until the tester confirms
```

Several hard triggers: one `- Tag:` line naming each, comma-separated; under `## Hard triggers`
each of the three has its line, "yes" or "no" and what you checked. Each lint finding: one line
under `## Lint`, the case's key and what is wrong. `Apply:` is "may go on after the confirmation" only for
`test-gen-ready`. A setting your instructions changed: one line each under `## Settings`, the
setting, its value and the source ("Bands: test-gen-ready from 70 (team rule)").

## What the tag changes

**The checkpoint line, always.** One line copied from the record's result,
`Checkpoint: <tag> (<score>/100)`, then who acts: "Checkpoint: tester-review (71/100), the tester
confirms how AC-3 is read"; a hard trigger, "Checkpoint: po-adjustment, needs PO/BA + dev". It is
the first line of the reply that shares the case file, in every run: a review or none, an apply
or none, someone here or nobody. A run that ends without it has hidden its own checkpoint.

**Someone here.** Nothing is decided for the member. Under the checkpoint line, the reply names
each hard trigger and each criterion that lost points. The Cases review question carries the line
after the counts: "`ROOM-214 · cases v1`: 4 test cases written. Checkpoint: tester-review
(71/100). Is `cases.md` ok?". Their answer decides, as always, and the swarm card is still the
apply confirmation. Only `test-gen-ready` leaves "OK, go to Apply" the recommended choice of that
card: with any other tag no choice is recommended.

**Nobody here.** Only `test-gen-ready` goes on to Apply, and only as `test-generation`'s "Nobody is
here" allows: this skill never lets a run apply by itself. Any other tag: nothing is written into
the test tool, the case file and its record are the result, and the report opens with the tag, who
acts and what they do.

**The report**, always: the checkpoint line first, then each criterion that lost points, each
hard trigger, who acts and what, and whether the apply went on or is paused.

## What a replacement keeps

A skill a rule names in this one's place may change every setting and every rule, and add tags of
its own, but keeps:
- the record at `test-cases/<source>/checkpoint.md`, with one `- Tag:`, `- tgq_score:`,
  `- Who acts:` and `- Apply:` line each: a pipeline reads them by name;
- `test-gen-ready` as the one tag that lets an unattended run apply, meaning nobody needs to look;
  any other tag pauses it.
