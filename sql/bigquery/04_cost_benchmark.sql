-- Stage 4: Dry-Run Query Cost Benchmark (Unpartitioned Public Table vs Partitioned/Clustered ecommerce_mart)

-- Query A: Unpartitioned Full Scan across public table
SELECT
  u.traffic_source,
  oi.status AS order_status,
  COUNT(*) AS line_items,
  ROUND(SUM(oi.sale_price), 2) AS gross_sales
FROM `bigquery-public-data.thelook_ecommerce.order_items` oi
JOIN `bigquery-public-data.thelook_ecommerce.users` u
  ON oi.user_id = u.id
WHERE DATE(oi.created_at) BETWEEN '2024-01-01' AND '2024-06-30'
  AND u.traffic_source = 'Search'
  AND oi.status = 'Complete'
GROUP BY u.traffic_source, oi.status;

-- Query B: Partition-Pruned & Clustered Scan on ecommerce_mart.fact_order_items
SELECT
  traffic_source,
  order_status,
  COUNT(*) AS line_items,
  ROUND(SUM(sale_price), 2) AS gross_sales,
  ROUND(SUM(gross_margin), 2) AS gross_margin
FROM `ecommerce_mart.fact_order_items`
WHERE order_date BETWEEN '2024-01-01' AND '2024-06-30'
  AND traffic_source = 'Search'
  AND order_status = 'Complete'
GROUP BY traffic_source, order_status;
