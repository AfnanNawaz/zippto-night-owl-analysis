-- 01_clean.sql : raw CSVs -> cleaned analytical tables (DuckDB)
-- Input folder is raw/ (download the zip from the brief and unzip there).

CREATE OR REPLACE TABLE raw_orders AS
SELECT * FROM read_csv('raw/orders.csv', all_varchar = true, header = true);

CREATE OR REPLACE TABLE stores AS SELECT * FROM read_csv('raw/stores.csv', header = true);
CREATE OR REPLACE TABLE customers AS SELECT * FROM read_csv('raw/customers.csv', header = true);
CREATE OR REPLACE TABLE experiment AS SELECT * FROM read_csv('raw/experiment_assignment.csv', header = true);
CREATE OR REPLACE TABLE rider_cost AS SELECT * FROM read_csv('raw/cost_rider_by_hour.csv', header = true);

-- Cost parameters (from cost_sheet.json) and launch timestamp (IST)
CREATE OR REPLACE TABLE params AS
SELECT 0.22 AS gross_margin, 7.0 AS packaging, 2300.0 AS night_store_cost,
       TIMESTAMP '2026-09-28 00:00:00' AS launch_ts;

-- Step 1: type + normalise. legacy_pos rows carry a trailing Z (UTC); app rows are IST.
CREATE OR REPLACE TABLE stg_orders AS
SELECT
    order_id,
    regexp_replace(order_id, '-R$', '')                       AS base_order_id,
    order_id LIKE '%-R'                                       AS is_refund_row,
    customer_id, store_id, rider_id,
    CASE lower(trim(city))
        WHEN 'bengaluru' THEN 'Bengaluru' WHEN 'bangalore' THEN 'Bengaluru' WHEN 'blr' THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'    WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'  WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad' WHEN 'hyd'       THEN 'Hyderabad'
    END                                                       AS city,
    source_system,
    created_at                                                AS created_at_raw,
    created_at LIKE '%Z'                                      AS ts_is_utc,
    CASE WHEN created_at LIKE '%Z'
         THEN CAST(replace(replace(created_at, 'T', ' '), 'Z', '') AS TIMESTAMP) + INTERVAL 330 MINUTE
         ELSE CAST(created_at AS TIMESTAMP) END               AS ist_ts,
    CASE WHEN created_at LIKE '%Z'
         THEN CAST(replace(replace(created_at, 'T', ' '), 'Z', '') AS TIMESTAMP)
         ELSE CAST(created_at AS TIMESTAMP) END               AS naive_ts,
    status,
    CAST(gmv AS DOUBLE)                AS gmv,
    CAST(discount AS DOUBLE)           AS discount,
    CAST(delivery_fee AS DOUBLE)       AS delivery_fee,
    nullif(promo_code, '')             AS promo_code,
    CAST(promised_minutes AS INTEGER)  AS promised_minutes,
    TRY_CAST(nullif(delivered_minutes, '') AS DOUBLE) AS delivered_minutes,
    lower(is_test) = 'true' OR customer_id = 'C_TEST_QA' OR order_id LIKE 'T%' AS is_test
FROM raw_orders;

-- Step 2: de-duplicate on order_id. Duplicates are the same order logged by both systems (or twice):
-- identical except city spelling and timestamp format; after UTC->IST they are the same instant.
-- Keep the app (IST) copy.
CREATE OR REPLACE TABLE stg_dedup AS
SELECT * EXCLUDE (rn) FROM (
    SELECT *, row_number() OVER (PARTITION BY order_id ORDER BY (source_system = 'app') DESC, created_at_raw) AS rn
    FROM stg_orders
) WHERE rn = 1;

-- Refund rows: negative GMV, linked to the original order by order_id. They are stamped 6h after the order,
-- so they are attributed to the ORIGINAL order's hour band, never to their own timestamp.
CREATE OR REPLACE TABLE refunds_clean AS
SELECT base_order_id AS order_id, -gmv AS refund_gmv
FROM stg_dedup
WHERE is_refund_row AND NOT is_test AND status = 'REFUNDED';

-- Cleaned delivered orders (one row per order) with all analytic fields.
CREATE OR REPLACE TABLE orders_clean AS
WITH base AS (
    SELECT s.*, st.night_enabled
    FROM stg_dedup s JOIN stores st USING (store_id)
    WHERE NOT s.is_refund_row AND NOT s.is_test AND s.status = 'DELIVERED'
), enriched AS (
    SELECT b.*,
           COALESCE(r.refund_gmv, 0)                          AS refund_gmv,
           CAST(ist_ts AS DATE)                               AS order_date,
           hour(ist_ts)                                       AS hour_ist,
           hour(ist_ts) < 4                                   AS is_night,
           ist_ts >= (SELECT launch_ts FROM params)           AS since_launch,
           CAST(floor(date_diff('day', DATE '2026-08-03', CAST(ist_ts AS DATE)) / 7) + 1 AS INTEGER) AS week_no,
           CASE WHEN hour(ist_ts) < 2 THEN '1. 00-02 night'
                WHEN hour(ist_ts) < 4 THEN '2. 02-04 night'
                WHEN hour(ist_ts) < 7 THEN '3. 04-07 early morning'
                WHEN hour(ist_ts) < 11 THEN '4. 07-11 morning'
                WHEN hour(ist_ts) < 16 THEN '5. 11-16 afternoon'
                WHEN hour(ist_ts) < 21 THEN '6. 16-21 evening'
                ELSE '7. 21-24 late evening' END              AS hour_band,
           delivered_minutes <= promised_minutes              AS on_time
    FROM base b LEFT JOIN refunds_clean r USING (order_id)
)
SELECT e.*,
       (SELECT gross_margin FROM params) * (gmv - discount) + delivery_fee AS net_revenue,
       rc.rider_cost_per_order                                              AS rider_cost,
       (SELECT packaging FROM params)                                       AS packaging_cost
FROM enriched e JOIN rider_cost rc ON rc.hour = e.hour_ist;

-- Night store cost: every night-enabled store, every night since launch, INR 2,300, whether or not it had orders.
CREATE OR REPLACE TABLE night_store_cost AS
WITH nights AS (
    SELECT count(DISTINCT order_date) AS n_nights FROM orders_clean WHERE since_launch
), cnt AS (
    SELECT store_id, count(*) AS night_orders FROM orders_clean WHERE is_night AND since_launch GROUP BY 1
)
SELECT s.store_id, s.city, n.n_nights,
       n.n_nights * (SELECT night_store_cost FROM params) AS store_cost_total,
       COALESCE(c.night_orders, 0) AS night_orders
FROM stores s CROSS JOIN nights n LEFT JOIN cnt c USING (store_id)
WHERE s.night_enabled;

-- Per-order margin: each store's night cost is spread over that store's own night orders since launch.
-- (A store-night with zero orders still costs INR 2,300; it is carried by the store's other night orders.)
CREATE OR REPLACE TABLE orders_margin AS
SELECT o.*,
       CASE WHEN o.is_night AND o.since_launch THEN n.store_cost_total / n.night_orders ELSE 0 END AS store_cost,
       o.net_revenue - o.rider_cost - o.packaging_cost
         - CASE WHEN o.is_night AND o.since_launch THEN n.store_cost_total / n.night_orders ELSE 0 END AS contribution_margin,
       CASE WHEN o.since_launch AND o.is_night THEN 'night'
            WHEN o.since_launch THEN 'day' ELSE 'pre-launch' END AS segment
FROM orders_clean o
LEFT JOIN night_store_cost n ON n.store_id = o.store_id;

-- Data-quality log: every issue, rows affected, fix, counts before and after.
CREATE OR REPLACE TABLE dq_log AS
SELECT 1 AS id, 'Raw rows loaded' AS issue, (SELECT count(*) FROM raw_orders) AS rows_affected,
       'Starting point: orders.csv as delivered' AS fix, NULL::BIGINT AS rows_before, NULL::BIGINT AS rows_after
UNION ALL SELECT 2, 'Timestamps stamped UTC (legacy_pos, trailing Z); app rows are IST',
       (SELECT count(*) FROM stg_orders WHERE ts_is_utc),
       'Converted +5:30 to IST before any hour/day bucketing. Z <=> legacy_pos on 100% of rows; duplicates only line up as the same instant after conversion',
       NULL, NULL
UNION ALL SELECT 3, '  UTC rows whose night/day label would flip if left unconverted',
       (SELECT count(*) FROM stg_orders WHERE ts_is_utc AND (hour(ist_ts) < 4) <> (hour(naive_ts) < 4)),
       'Matters for the 00:00-04:00 window: these orders are mislabelled (and mis-costed on rider hour) without the fix', NULL, NULL
UNION ALL SELECT 4, 'City spellings (13 raw variants incl. case/whitespace/aliases) -> 4 cities',
       (SELECT count(*) FROM raw_orders WHERE city NOT IN ('Bengaluru', 'Mumbai', 'Gurugram', 'Hyderabad')),
       'lower(trim()) mapping: Bangalore/BLR->Bengaluru, Bombay->Mumbai, Gurgaon->Gurugram, Hyd->Hyderabad',
       (SELECT count(DISTINCT city) FROM raw_orders), (SELECT count(DISTINCT city) FROM stg_orders)
UNION ALL SELECT 5, 'Test orders (is_test / customer C_TEST_QA / T-prefixed ids)',
       (SELECT count(*) FROM stg_orders WHERE is_test), 'Removed',
       (SELECT count(*) FROM stg_orders), (SELECT count(*) FROM stg_orders WHERE NOT is_test)
UNION ALL SELECT 6, 'Duplicate order rows (same order_id twice; differ in city spelling / timestamp format)',
       (SELECT count(*) - count(DISTINCT order_id) FROM stg_orders),
       'Kept one row per order_id (app/IST copy preferred)',
       (SELECT count(*) FROM stg_orders), (SELECT count(DISTINCT order_id) FROM stg_orders)
UNION ALL SELECT 7, '  of which exact full-row duplicates (naive SELECT DISTINCT catches only these)',
       (SELECT count(*) FROM raw_orders) - (SELECT count(*) FROM (SELECT DISTINCT * FROM raw_orders)),
       'Not sufficient: 2/3 of duplicates differ in city spelling or timestamp format', NULL, NULL
UNION ALL SELECT 8, '  duplicates that are test rows / refund rows (included in row 6)',
       (SELECT count(*) FROM (SELECT order_id FROM stg_orders GROUP BY 1 HAVING count(*) > 1 AND bool_or(is_test))) +
       (SELECT count(*) FROM (SELECT order_id FROM stg_orders GROUP BY 1 HAVING count(*) > 1 AND bool_or(is_refund_row))),
       'Informational: test duplicates + refund-row duplicates', NULL, NULL
UNION ALL SELECT 9, 'Refund rows (order_id ends -R, negative GMV, status REFUNDED; stamped +6h after order)',
       (SELECT count(*) FROM stg_orders WHERE is_refund_row),
       'Separated from orders, de-duplicated, linked to original order_id; band/day taken from the ORIGINAL order time',
       (SELECT count(*) FROM stg_orders WHERE is_refund_row), (SELECT count(*) FROM refunds_clean)
UNION ALL SELECT 10, '  refund rows whose own timestamp is in a different night/day class than the original order (refund is stamped +6h)',
       (SELECT count(*) FROM stg_dedup r JOIN stg_dedup o ON o.order_id = r.base_order_id AND NOT o.is_refund_row
        WHERE r.is_refund_row AND NOT r.is_test AND (hour(r.ist_ts) < 4) <> (hour(o.ist_ts) < 4)),
       'Attributing a refund by its own timestamp would move night refunds into the day (and day refunds into the night window); we use the original order', NULL, NULL
UNION ALL SELECT 11, 'Cancelled orders (non-test, de-duplicated)',
       (SELECT count(*) FROM stg_dedup WHERE status = 'CANCELLED' AND NOT is_test), 'Excluded: delivered orders only', NULL, NULL
UNION ALL SELECT 12, 'FINAL cleaned delivered orders (all 16 weeks)',
       (SELECT count(*) FROM orders_clean), 'orders_clean (one row per delivered, non-test, de-duplicated order)',
       (SELECT count(*) FROM raw_orders), (SELECT count(*) FROM orders_clean);
