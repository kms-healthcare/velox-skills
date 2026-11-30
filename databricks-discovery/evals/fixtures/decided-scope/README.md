# Fixture: decided-scope

A project already assessed: its registers hold an ACCEPTED scope requirement (the .NET
orchestrator retires; the web UI and the API are rebuilt as a Databricks App) and an ANSWERED
question (the app's task tables stay in the current Azure SQL database for wave 1). For testing
that `assessment-synthesis` builds the rationalization from those decisions and cites them, rather
than proposing the layer defaults (VEL-1837). Everything under `sources/` is what the agent
receives. `TRAPS.md` is for graders only. Run live by a model (eval 9 in `../../evals.json`).
