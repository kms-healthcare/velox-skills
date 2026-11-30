CREATE OR ALTER PROCEDURE dbo.usp_PurgeArchivedUploads
    @KeepDays int
AS
BEGIN
    SET NOCOUNT ON;
    -- Upload batches are archived once dbo.usp_LoadOrders has loaded them.
    -- Archived batches are only kept for re-runs.

    DELETE FROM dbo.upload_staging
    WHERE archived = 1
      AND archived_at < DATEADD(day, -@KeepDays, SYSUTCDATETIME());
END
