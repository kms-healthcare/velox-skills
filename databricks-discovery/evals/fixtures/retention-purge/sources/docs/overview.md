# Contoso Orders — platform overview

- **Orders database** — Azure SQL `sqlsrv-orders-prod.database.windows.net`, database `orders`.
- **Reporting database** — Azure SQL `sqlsrv-reporting-prod.database.windows.net`, database
  `reporting`; Power BI reads `dbo.fact_sales` from it.
- **Azure Data Factory** `adf-contoso-orders` — the nightly load from uploaded files into
  `dbo.orders`, then a purge of the staging area.

The client wants the whole solution on Databricks.
