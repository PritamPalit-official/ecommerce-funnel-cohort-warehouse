-- Stage 1: Raw Grain Audit, Dimensions, and Partitioned/Clustered Order-Items Fact (Google BigQuery Standard SQL)

CREATE SCHEMA IF NOT EXISTS `ecommerce_mart`;

-- 1. Raw grain duplicate audit view
CREATE OR REPLACE VIEW `ecommerce_mart.v_grain_audit` AS
SELECT
  COUNT(*) AS raw_order_item_rows,
  COUNT(DISTINCT id) AS distinct_order_item_ids,
  COUNT(*) - COUNT(DISTINCT id) AS duplicate_order_item_rows
FROM `bigquery-public-data.thelook_ecommerce.order_items`;

-- 2. dim_users (PK: user_id)
CREATE OR REPLACE TABLE `ecommerce_mart.dim_users` AS
WITH first_realized_order AS (
  SELECT
    user_id,
    DATE(MIN(created_at)) AS first_order_date
  FROM `bigquery-public-data.thelook_ecommerce.order_items`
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
  DATE(u.created_at) AS signup_date,
  f.first_order_date
FROM `bigquery-public-data.thelook_ecommerce.users` u
LEFT JOIN first_realized_order f
  ON u.id = f.user_id;

-- 3. dim_products (PK: product_id)
CREATE OR REPLACE TABLE `ecommerce_mart.dim_products` AS
SELECT
  id AS product_id,
  category,
  brand,
  department,
  retail_price,
  cost AS unit_cost
FROM `bigquery-public-data.thelook_ecommerce.products`;

-- 4. fact_order_items (PK: order_item_id, Partitioned by order_date, Clustered by traffic_source, order_status)
CREATE OR REPLACE TABLE `ecommerce_mart.fact_order_items`
PARTITION BY order_date
CLUSTER BY traffic_source, order_status AS
WITH dedup_items AS (
  SELECT
    oi.id AS order_item_id,
    oi.order_id,
    oi.user_id,
    oi.product_id,
    oi.created_at,
    DATE(oi.created_at) AS order_date,
    oi.status AS order_status,
    oi.sale_price
  FROM `bigquery-public-data.thelook_ecommerce.order_items` oi
  QUALIFY ROW_NUMBER() OVER (PARTITION BY oi.id ORDER BY oi.created_at DESC) = 1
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
JOIN `ecommerce_mart.dim_users` u
  ON d.user_id = u.user_id
JOIN `ecommerce_mart.dim_products` p
  ON d.product_id = p.product_id;

-- 5. Category return and cancellation monitoring view (kept separate from realized net revenue)
CREATE OR REPLACE VIEW `ecommerce_mart.v_category_return_rates` AS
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
FROM `ecommerce_mart.fact_order_items` f
JOIN `ecommerce_mart.dim_products` p
  ON f.product_id = p.product_id
GROUP BY p.category, p.department
ORDER BY return_rate_pct DESC;
