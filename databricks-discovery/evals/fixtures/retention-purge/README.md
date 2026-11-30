# Fixture: retention-purge

An Azure Data Factory + Azure SQL estate for testing that `legacy-etl-archaeology` reads what a
delete removes before calling it a retention CONFLICT, and finds a destructive statement in a
pipeline nothing schedules (VEL-1833). Everything under `sources/` is what the agent receives.
`TRAPS.md` is for graders only. Run live by a model (eval 8 in `../../evals.json`); there is no
script grader.
