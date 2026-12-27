# Answer table: the 12 business questions

All answers are on cleaned, delivered orders, IST timestamps. Night = 00:00-04:00 IST. Since launch = on or after 28 Sep 2026 00:00 IST.
Queries live in [`sql/02_answers.sql`](../sql/02_answers.sql) (tables built in [`sql/01_clean.sql`](../sql/01_clean.sql)) and are reproduced below. Every answer was independently re-computed in pandas from the raw CSVs by [`src/validate.py`](../src/validate.py).

| # | Question | Answer |
|---|---|---|
| Q1 | Delivered orders after cleaning (all 16 weeks) | **316,981** delivered orders |
| Q2 | Net GMV (GMV - refunds) by city since launch, ranked | 1. Bengaluru: INR 32,123,771.74<br>2. Mumbai: INR 29,164,027.49<br>3. Gurugram: INR 17,017,372.66<br>4. Hyderabad: INR 16,815,852.52 |
| Q3 | Share of orders since launch that are night orders (%) | **16.89%** (29,343 of 173,726) |
| Q4 | Average order value (GMV) of night and day orders since launch | Night: INR 475.08<br>Day: INR 575.30 |
| Q5 | On-time % (delivered_minutes <= promised_minutes) night vs day since launch | Night: 80.31%<br>Day: 66.58% |
| Q6 | Contribution margin per order, night vs day since launch | Night: INR -21.52 per order<br>Day: INR 97.17 per order |
| Q7 | City with the most negative contribution margin per night order (since launch) | **Hyderabad**: INR -52.14 per night order (then Gurugram -50.65, Mumbai -9.41, Bengaluru -1.77) |
| Q8 | Night repeat rate: of customers with a night order since launch, % with 2+ night orders | **85.72%** (7,687 of 8,968 night customers) |
| Q9 | Refund rate (refunded GMV / GMV) night vs day since launch. Refunds attributed to the ORIGINAL order's time. | Night: 2.72%<br>Day: 1.81% |
| Q10 | Duplicate order rows removed | **3,702** rows |
| Q11 | Raw rows with timestamps stamped in UTC (legacy_pos, trailing Z) | **102,224** rows |
| Q12 | Experiment - night orders per assigned user since launch (all assigned users in denominator) | Free delivery 0.7467 vs control 0.6501 night orders per assigned user; **lift +14.85%** |

## Queries

### Q1. Delivered orders after cleaning (all 16 weeks)

```sql
SELECT count(*) AS delivered_orders FROM orders_clean;
```

### Q2. Net GMV (GMV - refunds) by city since launch, ranked

```sql
SELECT rank() OVER (ORDER BY sum(gmv - refund_gmv) DESC) AS rnk, city,
       round(sum(gmv - refund_gmv), 2) AS net_gmv, round(sum(gmv), 2) AS gmv, round(sum(refund_gmv), 2) AS refunds
FROM orders_clean WHERE since_launch GROUP BY city ORDER BY rnk;
```

### Q3. Share of orders since launch that are night orders (%)

```sql
SELECT round(100.0 * count(*) FILTER (WHERE is_night) / count(*), 2) AS night_share_pct,
       count(*) FILTER (WHERE is_night) AS night_orders, count(*) AS all_orders
FROM orders_clean WHERE since_launch;
```

### Q4. Average order value (GMV) of night and day orders since launch

```sql
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS segment, round(avg(gmv), 2) AS aov_gmv, count(*) AS orders
FROM orders_clean WHERE since_launch GROUP BY 1 ORDER BY 1 DESC;
```

### Q5. On-time % (delivered_minutes <= promised_minutes) night vs day since launch

```sql
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS segment,
       round(100.0 * avg(on_time::INT), 2) AS on_time_pct, count(*) AS orders
FROM orders_clean WHERE since_launch GROUP BY 1 ORDER BY 1 DESC;
```

### Q6. Contribution margin per order, night vs day since launch

```sql
--     net revenue = 22% x (GMV - discount) + delivery fee; minus rider (by order hour), packaging 7, night store cost
--     night store cost = 16 night-enabled stores x nights since launch x INR 2,300 (incl. store-nights with no orders)
WITH seg AS (
    SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS segment, count(*) AS orders,
           sum(net_revenue) AS net_revenue, sum(rider_cost) AS rider, sum(packaging_cost) AS packaging
    FROM orders_clean WHERE since_launch GROUP BY 1
), store AS (SELECT sum(store_cost_total) AS store_cost FROM night_store_cost)
SELECT segment, orders,
       round(net_revenue / orders, 2) AS net_revenue_per_order, round(rider / orders, 2) AS rider_per_order,
       round(packaging / orders, 2) AS packaging_per_order,
       round(CASE WHEN segment = 'night' THEN store_cost / orders ELSE 0 END, 2) AS store_cost_per_order,
       round((net_revenue - rider - packaging - CASE WHEN segment = 'night' THEN store_cost ELSE 0 END) / orders, 2) AS contribution_margin_per_order,
       round(net_revenue - rider - packaging - CASE WHEN segment = 'night' THEN store_cost ELSE 0 END, 0) AS total_contribution
FROM seg, store ORDER BY segment DESC;
```

### Q7. City with the most negative contribution margin per night order (since launch)

```sql
WITH n AS (
    SELECT city, count(*) AS night_orders, sum(net_revenue - rider_cost - packaging_cost) AS pre_store
    FROM orders_clean WHERE since_launch AND is_night GROUP BY city
), s AS (SELECT city, sum(store_cost_total) AS store_cost FROM night_store_cost GROUP BY city)
SELECT rank() OVER (ORDER BY (pre_store - store_cost) / night_orders) AS rnk, n.city, night_orders,
       round((pre_store - store_cost) / night_orders, 2) AS cm_per_night_order, round(store_cost, 0) AS store_cost
FROM n JOIN s USING (city) ORDER BY rnk;
```

### Q8. Night repeat rate: of customers with a night order since launch, % with 2+ night orders

```sql
WITH c AS (SELECT customer_id, count(*) AS n FROM orders_clean WHERE since_launch AND is_night GROUP BY 1)
SELECT round(100.0 * count(*) FILTER (WHERE n >= 2) / count(*), 2) AS night_repeat_rate_pct,
       count(*) FILTER (WHERE n >= 2) AS repeaters, count(*) AS night_customers
FROM c;
```

### Q9. Refund rate (refunded GMV / GMV) night vs day since launch. Refunds attributed to the ORIGINAL order's time.

```sql
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS segment,
       round(100.0 * sum(refund_gmv) / sum(gmv), 2) AS refund_rate_pct,
       round(sum(refund_gmv), 0) AS refunded_gmv, round(sum(gmv), 0) AS gmv,
       round(100.0 * count(*) FILTER (WHERE refund_gmv > 0) / count(*), 2) AS pct_orders_refunded
FROM orders_clean WHERE since_launch GROUP BY 1 ORDER BY 1 DESC;
```

### Q10. Duplicate order rows removed

```sql
SELECT count(*) - count(DISTINCT order_id) AS duplicate_rows_removed FROM stg_orders;
```

### Q11. Raw rows with timestamps stamped in UTC (legacy_pos, trailing Z)

```sql
SELECT count(*) AS raw_utc_rows FROM raw_orders WHERE created_at LIKE '%Z';
```

### Q12. Experiment - night orders per assigned user since launch (all assigned users in denominator)

```sql
WITH u AS (
    SELECT e.customer_id, e.experiment_group, count(o.order_id) AS night_orders
    FROM experiment e
    LEFT JOIN orders_clean o ON o.customer_id = e.customer_id AND o.since_launch AND o.is_night
    GROUP BY 1, 2
), g AS (
    SELECT experiment_group, count(*) AS users, sum(night_orders) AS night_orders,
           sum(night_orders)::DOUBLE / count(*) AS orders_per_user
    FROM u GROUP BY 1
)
SELECT f.users AS free_users, f.night_orders AS free_night_orders, round(f.orders_per_user, 4) AS free_orders_per_user,
       c.users AS control_users, c.night_orders AS control_night_orders, round(c.orders_per_user, 4) AS control_orders_per_user,
       round(100.0 * (f.orders_per_user / c.orders_per_user - 1), 2) AS lift_pct
FROM g f, g c WHERE f.experiment_group = 'free_delivery' AND c.experiment_group = 'control';
```
