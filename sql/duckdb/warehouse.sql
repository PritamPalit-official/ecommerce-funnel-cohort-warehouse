-- Local DuckDB Execution Mirror of BigQuery Warehouse Logic (ecommerce_mart)

CREATE OR REPLACE VIEW v_grain_audit AS
SELECT
  COUNT(*) AS raw_order_item_rows,
  COUNT(DISTINCT id) AS distinct_order_item_ids,
  COUNT(*) - COUNT(DISTINCT id) AS duplicate_order_item_rows
FROM raw_order_items;

CREATE OR REPLACE TABLE dim_users AS
WITH first_realized_order AS (
  SELECT
    user_id,
    CAST(MIN(created_at) AS DATE) AS first_order_date
  FROM raw_order_items
  WHERE status NOT IN ('Cancelled', 'Returned')
  GROUP BY user_id
)
SELECT
  u.id AS user_id,
  u.traffic_source,
  u.country,
  u.gender,
  CASE
    WHEN u.age < 25 THEN '18-24'
    WHEN u.age BETWEEN 25 AND 34 THEN '25-34'
    WHEN u.age BETWEEN 35 AND 44 THEN '35-44'
    WHEN u.age BETWEEN 45 AND 54 THEN '45-54'
    ELSE '55+'
  END AS age_group,
  CAST(u.created_at AS DATE) AS signup_date,
  f.first_order_date
FROM raw_users u
LEFT JOIN first_realized_order f
  ON u.id = f.user_id;

CREATE OR REPLACE TABLE dim_products AS
SELECT
  id AS product_id,
  category,
  brand,
  department,
  retail_price,
  cost AS unit_cost
FROM raw_products;

CREATE OR REPLACE TABLE fact_order_items AS
WITH dedup_items AS (
  SELECT
    oi.id AS order_item_id,
    oi.order_id,
    oi.user_id,
    oi.product_id,
    CAST(oi.created_at AS TIMESTAMP) AS created_at,
    CAST(oi.created_at AS DATE) AS order_date,
    oi.status AS order_status,
    oi.sale_price,
    ROW_NUMBER() OVER (PARTITION BY oi.id ORDER BY CAST(oi.created_at AS TIMESTAMP) DESC) AS rn
  FROM raw_order_items oi
)
SELECT
  d.order_item_id,
  d.order_id,
  d.user_id,
  d.product_id,
  d.created_at,
  d.order_date,
  u.traffic_source,
  d.order_status,
  d.sale_price,
  p.unit_cost,
  CASE
    WHEN d.order_status IN ('Cancelled', 'Returned') THEN 0.0
    ELSE d.sale_price - p.unit_cost
  END AS gross_margin,
  CASE
    WHEN d.order_status IN ('Cancelled', 'Returned') THEN 0.0
    ELSE d.sale_price
  END AS realized_net_revenue
FROM dedup_items d
JOIN dim_users u ON d.user_id = u.user_id
JOIN dim_products p ON d.product_id = p.product_id
WHERE d.rn = 1;

CREATE OR REPLACE VIEW v_category_return_rates AS
SELECT
  p.category,
  p.department,
  COUNT(*) AS total_items,
  SUM(CASE WHEN f.order_status = 'Returned' THEN 1 ELSE 0 END) AS returned_items,
  SUM(CASE WHEN f.order_status = 'Cancelled' THEN 1 ELSE 0 END) AS cancelled_items,
  ROUND(100.0 * SUM(CASE WHEN f.order_status = 'Returned' THEN 1 ELSE 0 END) / COUNT(*), 2) AS return_rate_pct,
  ROUND(100.0 * SUM(CASE WHEN f.order_status = 'Cancelled' THEN 1 ELSE 0 END) / COUNT(*), 2) AS cancel_rate_pct,
  ROUND(SUM(f.realized_net_revenue), 2) AS realized_net_revenue,
  ROUND(SUM(f.gross_margin), 2) AS realized_gross_margin
FROM fact_order_items f
JOIN dim_products p ON f.product_id = p.product_id
GROUP BY p.category, p.department
ORDER BY return_rate_pct DESC;

-- 30-Minute Inactivity LAG() Clickstream Sessionization
CREATE OR REPLACE TABLE fact_sessions AS
WITH ordered_events AS (
  SELECT
    user_id,
    session_id AS raw_session_id,
    CAST(created_at AS TIMESTAMP) AS created_at,
    event_type,
    traffic_source,
    browser,
    date_diff(
      'minute',
      LAG(CAST(created_at AS TIMESTAMP)) OVER (PARTITION BY user_id ORDER BY CAST(created_at AS TIMESTAMP)),
      CAST(created_at AS TIMESTAMP)
    ) AS mins_since_prev_event
  FROM raw_events
  WHERE user_id IS NOT NULL
),
session_flags AS (
  SELECT
    *,
    SUM(CASE WHEN mins_since_prev_event IS NULL OR mins_since_prev_event > 30 THEN 1 ELSE 0 END)
      OVER (PARTITION BY user_id ORDER BY created_at) AS user_session_seq
  FROM ordered_events
)
SELECT
  CAST(user_id AS VARCHAR) || '_' || CAST(user_session_seq AS VARCHAR) AS session_id,
  user_id,
  CAST(MIN(created_at) AS DATE) AS session_date,
  MIN(created_at) AS session_start_ts,
  ANY_VALUE(traffic_source) AS traffic_source,
  ANY_VALUE(browser) AS browser,
  MAX(CASE WHEN event_type IN ('home', 'department') THEN 1 ELSE 0 END) AS reached_home,
  MAX(CASE WHEN event_type = 'product' THEN 1 ELSE 0 END) AS reached_product,
  MAX(CASE WHEN event_type = 'cart' THEN 1 ELSE 0 END) AS reached_cart,
  MAX(CASE WHEN event_type = 'purchase' THEN 1 ELSE 0 END) AS reached_purchase
FROM session_flags
GROUP BY user_id, user_session_seq;

CREATE OR REPLACE VIEW v_funnel_conversion AS
SELECT
  traffic_source,
  browser,
  COUNT(*) AS total_sessions,
  SUM(reached_home) AS home_sessions,
  SUM(reached_product) AS product_sessions,
  SUM(reached_cart) AS cart_sessions,
  SUM(reached_purchase) AS purchase_sessions,
  ROUND(100.0 * SUM(reached_product) / NULLIF(COUNT(*), 0), 2) AS session_to_product_pct,
  ROUND(100.0 * SUM(reached_cart) / NULLIF(SUM(reached_product), 0), 2) AS product_to_cart_pct,
  ROUND(100.0 * SUM(reached_purchase) / NULLIF(SUM(reached_cart), 0), 2) AS cart_to_purchase_pct,
  ROUND(100.0 * SUM(reached_purchase) / NULLIF(COUNT(*), 0), 2) AS overall_session_cvr_pct
FROM fact_sessions
GROUP BY traffic_source, browser
ORDER BY total_sessions DESC;

CREATE OR REPLACE VIEW v_cohort_retention_ltv AS
WITH user_orders AS (
  SELECT
    f.user_id,
    u.traffic_source,
    date_trunc('month', u.first_order_date) AS cohort_month,
    date_trunc('month', f.order_date) AS order_month,
    SUM(f.realized_net_revenue) AS order_net_revenue,
    SUM(f.gross_margin) AS order_gross_margin
  FROM fact_order_items f
  JOIN dim_users u ON f.user_id = u.user_id
  WHERE f.order_status NOT IN ('Cancelled', 'Returned')
    AND u.first_order_date IS NOT NULL
  GROUP BY f.user_id, u.traffic_source, cohort_month, order_month
),
cohort_sizes AS (
  SELECT
    date_trunc('month', first_order_date) AS cohort_month,
    COUNT(DISTINCT user_id) AS cohort_users
  FROM dim_users
  WHERE first_order_date IS NOT NULL
  GROUP BY cohort_month
),
monthly_activity AS (
  SELECT
    cohort_month,
    date_diff('month', cohort_month, order_month) AS month_offset,
    COUNT(DISTINCT user_id) AS active_users,
    SUM(order_net_revenue) AS period_net_revenue,
    SUM(order_gross_margin) AS period_gross_margin
  FROM user_orders
  WHERE date_diff('month', cohort_month, order_month) BETWEEN 0 AND 12
  GROUP BY cohort_month, month_offset
)
SELECT
  CAST(m.cohort_month AS DATE) AS cohort_month,
  c.cohort_users,
  m.month_offset,
  m.active_users,
  ROUND(100.0 * m.active_users / c.cohort_users, 2) AS retention_pct,
  ROUND(m.period_gross_margin / c.cohort_users, 2) AS period_margin_per_user,
  ROUND(
    SUM(m.period_gross_margin / c.cohort_users)
      OVER (PARTITION BY m.cohort_month ORDER BY m.month_offset),
    2
  ) AS cumulative_ltv_margin_per_user
FROM monthly_activity m
JOIN cohort_sizes c ON m.cohort_month = c.cohort_month
ORDER BY m.cohort_month, m.month_offset;

CREATE OR REPLACE VIEW v_channel_ltv_6m AS
WITH user_channel_orders AS (
  SELECT
    u.traffic_source,
    f.user_id,
    date_diff('month', date_trunc('month', u.first_order_date), date_trunc('month', f.order_date)) AS month_offset,
    SUM(f.gross_margin) AS gross_margin,
    SUM(f.realized_net_revenue) AS net_revenue
  FROM fact_order_items f
  JOIN dim_users u ON f.user_id = u.user_id
  WHERE f.order_status NOT IN ('Cancelled', 'Returned')
    AND u.first_order_date IS NOT NULL
  GROUP BY u.traffic_source, f.user_id, month_offset
),
channel_users AS (
  SELECT
    traffic_source,
    COUNT(DISTINCT user_id) AS buyers
  FROM dim_users
  WHERE first_order_date IS NOT NULL
  GROUP BY traffic_source
)
SELECT
  cu.traffic_source,
  cu.buyers,
  ROUND(SUM(CASE WHEN uco.month_offset = 0 THEN uco.gross_margin ELSE 0 END) / cu.buyers, 2) AS m0_margin_per_buyer,
  ROUND(SUM(CASE WHEN uco.month_offset BETWEEN 0 AND 6 THEN uco.gross_margin ELSE 0 END) / cu.buyers, 2) AS m6_cumulative_ltv_margin,
  ROUND(SUM(CASE WHEN uco.month_offset BETWEEN 0 AND 6 THEN uco.net_revenue ELSE 0 END) / cu.buyers, 2) AS m6_cumulative_net_revenue
FROM channel_users cu
LEFT JOIN user_channel_orders uco ON cu.traffic_source = uco.traffic_source
GROUP BY cu.traffic_source, cu.buyers
ORDER BY m6_cumulative_ltv_margin DESC;
