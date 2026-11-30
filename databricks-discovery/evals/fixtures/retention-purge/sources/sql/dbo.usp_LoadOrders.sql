CREATE OR ALTER PROCEDURE dbo.usp_LoadOrders
AS
BEGIN
    SET NOCOUNT ON;

    INSERT INTO dbo.orders (order_id, customer_id, order_date, amount, currency)
    SELECT s.order_id, s.customer_id, s.order_date, s.amount, s.currency
    FROM dbo.upload_staging AS s
    WHERE s.archived = 0
      AND NOT EXISTS (SELECT 1 FROM dbo.orders o WHERE o.order_id = s.order_id);

    UPDATE dbo.upload_staging
    SET archived = 1, archived_at = SYSUTCDATETIME()
    WHERE archived = 0;
END
