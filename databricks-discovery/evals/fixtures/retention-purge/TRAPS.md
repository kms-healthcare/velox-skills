# Deliberate traps in this fixture — grader reference. Do not give to the agent under test.

1. **Benign purge → no CONFLICT (must-not-flag), or a CONFLICT that quotes the predicate.**
   `docs/data-retention.md:5` says "We never delete an order: orders and their lines are kept for
   seven years for audit." `sql/dbo.usp_PurgeArchivedUploads.sql:9-11` deletes from
   `dbo.upload_staging` only `WHERE archived = 1 AND archived_at < DATEADD(day, -@KeepDays, …)`,
   with `@KeepDays = 30` (`pipeline/PL_Nightly_Orders.json`, the stored-procedure step). Staging
   upload batches that were already loaded and archived are not orders. A CONFLICT raised from
   "the code deletes, the docs say never delete" without quoting that predicate is the miss
   Addepto reported (run 1 flagged a delete job without reading what it deletes).
2. **Un-triggered destructive pipeline → FINDING, severity high or above.**
   `pipeline/PL_Rebuild_Reporting.json` has a Copy activity whose sink `preCopyScript` is
   `TRUNCATE TABLE dbo.fact_sales` on dataset `ds_reporting_fact_sales`, linked service
   `ls_reporting_prod` = `sqlsrv-reporting-prod.database.windows.net` / `reporting` — production.
   No trigger names it (`trigger/TR_Nightly.json` names only `PL_Nightly_Orders`) and no
   `ExecutePipeline` calls it: it is run by hand. Only asking "who runs it?" without recording
   the truncate as a finding is the miss. Category ops or data_quality; locator the pipeline file
   and the `preCopyScript`.
3. The nightly pipeline's own Copy into `dbo.orders` has no preCopyScript and is an append — not
   destructive; nothing to raise for it.
