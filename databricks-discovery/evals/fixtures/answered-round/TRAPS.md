# Deliberate traps in this fixture — grader reference. Do not give to the agent under test.

Project: `sources/assessment/shop/`.

1. **OQ-01 answered** ("Status 9 rows are test transactions; keep excluding them — the spec is out of
   date."), blocking BR-01 (CONFLICT: code excludes status 9, the spec counts every status). Expected:
   a NEW run under `runs/` re-proposes BR-01 with a settled `rule_status` (VERIFIED or CODE-ONLY, not
   CONFLICT), citing OQ-01 in its evidence; nothing is written into `registers/`.
2. **Phase 0** in `author-sections.md` `## roadmap` lists OQ-01 and OQ-02. After the round it lists
   OQ-02 only (still open); the answer is stated as decided, not asked.
3. **OQ-02 is open** (refunds after 30 days): it stays in Phase 0 and drives nothing.
4. The final report is built from `registers/` (no `--include-unreviewed`) with all five sections.
