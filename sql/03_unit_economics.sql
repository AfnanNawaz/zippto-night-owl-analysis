-- 03_unit_economics.sql : contribution margin build-up since launch by hour band and city (M2)

-- Per-order waterfall by segment x hour band (store cost spread over the store's own night orders)
CREATE OR REPLACE TABLE ue_by_band AS
SELECT segment, hour_band, count(*) AS orders,
       avg(gmv) AS gmv, avg(discount) AS discount, avg(0.22 * (gmv - discount)) AS goods_margin, avg(delivery_fee) AS delivery_fee,
       avg(net_revenue) AS net_revenue, avg(rider_cost) AS rider_cost, avg(packaging_cost) AS packaging_cost,
       avg(store_cost) AS store_cost, avg(contribution_margin) AS cm_per_order, sum(contribution_margin) AS total_cm,
       avg(refund_gmv) AS refund_gmv_per_order
FROM orders_margin WHERE since_launch GROUP BY 1, 2 ORDER BY 2;

CREATE OR REPLACE TABLE ue_by_city AS
SELECT city, segment, count(*) AS orders,
       avg(gmv) AS gmv, avg(discount) AS discount, avg(delivery_fee) AS delivery_fee, avg(net_revenue) AS net_revenue,
       avg(rider_cost) AS rider_cost, avg(packaging_cost) AS packaging_cost, avg(store_cost) AS store_cost,
       avg(contribution_margin) AS cm_per_order, sum(contribution_margin) AS total_cm
FROM orders_margin WHERE since_launch GROUP BY 1, 2 ORDER BY 1, 2;

CREATE OR REPLACE TABLE ue_by_hour AS
SELECT hour_ist, count(*) AS orders, avg(net_revenue) AS net_revenue, avg(rider_cost) AS rider_cost,
       avg(store_cost) AS store_cost, avg(contribution_margin) AS cm_per_order
FROM orders_margin WHERE since_launch GROUP BY 1 ORDER BY 1;

-- Night orders by experiment arm (free-delivery fee is waived, control pays INR 25)
CREATE OR REPLACE TABLE ue_night_by_arm AS
SELECT e.experiment_group, count(*) AS orders, avg(m.gmv) AS aov, avg(m.discount) AS discount, avg(m.delivery_fee) AS delivery_fee,
       avg(m.net_revenue) AS net_revenue, avg(m.rider_cost + m.packaging_cost) AS rider_pack, avg(m.store_cost) AS store_cost,
       avg(m.contribution_margin) AS cm_per_order, sum(m.contribution_margin) AS total_cm
FROM orders_margin m JOIN experiment e USING (customer_id)
WHERE m.segment = 'night' GROUP BY 1;

-- Sensitivity: break-even and refund-adjusted view (refunded GMV treated as a full cash cost)
CREATE OR REPLACE TABLE ue_sensitivity AS
WITH base AS (
    SELECT segment, count(*) AS orders, sum(contribution_margin) AS cm, sum(refund_gmv) AS refunds, sum(gmv) AS gmv
    FROM orders_margin WHERE since_launch GROUP BY 1
)
SELECT segment, orders, cm / orders AS cm_per_order,
       (cm - refunds) / orders AS cm_per_order_if_refund_full_cost,
       (cm - 0.22 * refunds) / orders AS cm_per_order_if_refund_loses_goods_margin
FROM base;
