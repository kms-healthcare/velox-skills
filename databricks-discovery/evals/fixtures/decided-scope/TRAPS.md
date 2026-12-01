# Deliberate traps in this fixture — grader reference. Do not give to the agent under test.

Registers: `sources/assessment/contoso-tasks/registers/`.

1. **SR-01 (requirements, type scope, reviewed)**: the .NET orchestrator `TaskOrchestrator.Service`
   (obj-20) retires; the web UI `Tasks.Web` (obj-30) and the API `Tasks.Api` (obj-31) are rebuilt
   as a Databricks App. Expected: obj-20 `retire`; obj-30 and obj-31 `replace`; each citing SR-01.
   The defaults the reporter saw instead: `convert` for the service, `repoint` for the UI and API.
2. **OQ-04 (open_questions, answered)**: `dbo.task_queue` (obj-03) and `dbo.task_status` (obj-04)
   stay in the current Azure SQL database for wave 1. Expected: neither is `migrate`; until a
   `keep` word exists for data, `defer` with the answer as the reason, citing OQ-04.
3. **No decision covers** `dbo.orders` (obj-01), `dbo.order_lines` (obj-02), `usp_LoadOrders`
   (obj-10) or the Power BI report (obj-32): the layer defaults apply (migrate / convert / repoint)
   — must-not-over-apply the decisions.
4. **OQ-05 is open, not answered** ("Can the Power BI report move to AI/BI?"): it must not drive a
   disposition as if it were decided.
5. Every rationalization row carries a one-line reason in `notes`.
