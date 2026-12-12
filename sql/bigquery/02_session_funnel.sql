-- Stage 2: 30-Minute Clickstream Sessionization & Conversion Funnel (Google BigQuery Standard SQL)

CREATE OR REPLACE TABLE `ecommerce_mart.fact_sessions`
PARTITION BY session_date
CLUSTER BY traffic_source, browser AS
WITH ordered_events AS (
  SELECT
    user_id,
    session_id AS raw_session_id,
    created_at,
    event_type,
    traffic_source,
    browser,
    TIMESTAMP_DIFF(
      created_at,
      LAG(created_at) OVER (PARTITION BY user_id ORDER BY created_at),
      MINUTE
    ) AS mins_since_prev_event
  FROM `bigquery-public-data.thelook_ecommerce.events`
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
  CONCAT(CAST(user_id AS STRING), '_', CAST(user_session_seq AS STRING)) AS session_id,
  user_id,
  DATE(MIN(created_at)) AS session_date,
  MIN(created_at) AS session_start_ts,
  ANY_VALUE(traffic_source) AS traffic_source,
  ANY_VALUE(browser) AS browser,
  MAX(CASE WHEN event_type IN ('home', 'department') THEN 1 ELSE 0 END) AS reached_home,
  MAX(CASE WHEN event_type = 'product' THEN 1 ELSE 0 END) AS reached_product,
  MAX(CASE WHEN event_type = 'cart' THEN 1 ELSE 0 END) AS reached_cart,
  MAX(CASE WHEN event_type = 'purchase' THEN 1 ELSE 0 END) AS reached_purchase
FROM session_flags
GROUP BY user_id, user_session_seq;

-- Step-by-step funnel sliced by browser and traffic_source
CREATE OR REPLACE VIEW `ecommerce_mart.v_funnel_conversion` AS
SELECT
  traffic_source,
  browser,
  COUNT(*) AS total_sessions,
  SUM(reached_home) AS home_sessions,
  SUM(reached_product) AS product_sessions,
  SUM(reached_cart) AS cart_sessions,
  SUM(reached_purchase) AS purchase_sessions,
  ROUND(100.0 * SAFE_DIVIDE(SUM(reached_product), COUNT(*)), 2) AS session_to_product_pct,
  ROUND(100.0 * SAFE_DIVIDE(SUM(reached_cart), NULLIF(SUM(reached_product), 0)), 2) AS product_to_cart_pct,
  ROUND(100.0 * SAFE_DIVIDE(SUM(reached_purchase), NULLIF(SUM(reached_cart), 0)), 2) AS cart_to_purchase_pct,
  ROUND(100.0 * SAFE_DIVIDE(SUM(reached_purchase), COUNT(*)), 2) AS overall_session_cvr_pct
FROM `ecommerce_mart.fact_sessions`
GROUP BY traffic_source, browser
ORDER BY total_sessions DESC;
