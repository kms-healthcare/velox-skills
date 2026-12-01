CREATE TABLE dbo.orders (
    order_id     bigint        NOT NULL PRIMARY KEY,
    customer_id  bigint        NOT NULL,
    order_date   date          NOT NULL,
    amount       decimal(18,2) NOT NULL,
    currency     char(3)       NOT NULL
);

CREATE TABLE dbo.upload_staging (
    order_id     bigint        NOT NULL,
    customer_id  bigint        NOT NULL,
    order_date   date          NOT NULL,
    amount       decimal(18,2) NOT NULL,
    currency     char(3)       NOT NULL,
    archived     bit           NOT NULL DEFAULT 0,
    archived_at  datetime2     NULL
);
