# Contoso Orders — data retention

Owner: Finance Data Office · last reviewed 2025-03

We never delete an order: orders and their lines are kept for seven years for audit.

Uploaded order files land in a staging area before they are loaded. The reporting database
(`reporting`) is rebuilt from the orders database when the finance team needs a full refresh.

Personal data in orders follows the customer-erasure procedure (separate document).
