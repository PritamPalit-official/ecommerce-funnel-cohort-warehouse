-- Stage 3: Triangular Month 0-12 Retention & Cumulative Net-Margin LTV Cohorts (Google BigQuery Standard SQL)

CREATE OR REPLACE VIEW `ecommerce_mart.v_cohort_retention_ltv` AS
WITH user_orders AS (
  SELECT
    f.user_id,
    u.traffic_source,
    DATE_TRUNC(u.first_order_date, MONTH) AS cohort_month,
    DATE_TRUNC(f.order_date, MONTH) AS order_month,
    SUM(f.realized_net_revenue) AS order_net_revenue,
    SUM(f.gross_margin) AS order_gross_margin
  FROM `ecommerce_mart.fact_order_items` f
  JOIN `ecommerce_mart.dim_users` u
    ON f.user_id = u.user_id
  WHERE f.order_status NOT IN ('Cancelled', 'Returned')
    AND u.first_order_date IS NOT NULL
  GROUP BY f.user_id, u.traffic_source, cohort_month, order_month
),
cohort_sizes AS (
  SELECT
    DATE_TRUNC(first_order_date, MONTH) AS cohort_month,
    COUNT(DISTINCT user_id) AS cohort_users
  FROM `ecommerce_mart.dim_users`
  WHERE first_order_date IS NOT NULL
  GROUP BY cohort_month
),
monthly_activity AS (
  SELECT
    cohort_month,
    DATE_DIFF(order_month, cohort_month, MONTH) AS month_offset,
    COUNT(DISTINCT user_id) AS active_users,
    SUM(order_net_revenue) AS period_net_revenue,
    SUM(order_gross_margin) AS period_gross_margin
  FROM user_orders
  WHERE DATE_DIFF(order_month, cohort_month, MONTH) BETWEEN 0 AND 12
  GROUP BY cohort_month, month_offset
)
SELECT
  m.cohort_month,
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
JOIN cohort_sizes c
  ON m.cohort_month = c.cohort_month
ORDER BY m.cohort_month, m.month_offset;

-- Channel Ranking by 6-Month Cumulative Net-Margin LTV vs Month-0 First Order Margin
CREATE OR REPLACE VIEW `ecommerce_mart.v_channel_ltv_6m` AS
WITH user_channel_orders AS (
  SELECT
    u.traffic_source,
    f.user_id,
    DATE_DIFF(DATE_TRUNC(f.order_date, MONTH), DATE_TRUNC(u.first_order_date, MONTH), MONTH) AS month_offset,
    SUM(f.gross_margin) AS gross_margin,
    SUM(f.realized_net_revenue) AS net_revenue
  FROM `ecommerce_mart.fact_order_items` f
  JOIN `ecommerce_mart.dim_users` u
    ON f.user_id = u.user_id
  WHERE f.order_status NOT IN ('Cancelled', 'Returned')
    AND u.first_order_date IS NOT NULL
  GROUP BY u.traffic_source, f.user_id, month_offset
),
channel_users AS (
  SELECT
    traffic_source,
    COUNT(DISTINCT user_id) AS buyers
  FROM `ecommerce_mart.dim_users`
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
LEFT JOIN user_channel_orders uco
  ON cu.traffic_source = uco.traffic_source
GROUP BY cu.traffic_source, cu.buyers
ORDER BY m6_cumulative_ltv_margin DESC;
