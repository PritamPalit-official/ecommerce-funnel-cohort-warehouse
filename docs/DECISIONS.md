# Architectural & Modeling Decisions

1. **Dual Execution Mode (Google BigQuery Sandbox + Local DuckDB):**
   - Production DDL scripts in `sql/bigquery/` target `bigquery-public-data.thelook_ecommerce` inside Google BigQuery Sandbox (`ecommerce_mart`).
   - Because local environments without authenticated GCP credentials cannot execute BigQuery jobs directly, `sql/duckdb/warehouse.sql` + `whkit/simulate.py` provide an exact local DuckDB mirror and Hive-partitioned Parquet benchmark using matching schemas so every SQL rule (`LAG()` 30-min sessionization, deduplication, return exclusions, Month 0–12 LTV) is CI-tested offline via `pytest`.
2. **Clustering Schema Integrity on `fact_order_items`:** BigQuery requires clustering columns to exist in the target table. `01_dimensions.sql` joins `dim_users.traffic_source` into `fact_order_items` so `PARTITION BY order_date CLUSTER BY traffic_source, order_status` executes without error.
3. **Revenue Integrity Rule:** Line items marked `Cancelled` or `Returned` contribute `$0.00` to `realized_net_revenue` and `gross_margin`, while `v_category_return_rates` isolates return & cancellation friction by category and department.
4. **30-Minute Clickstream Sessionization:** Raw `session_id`s are ignored in favor of deterministic event sorting partitioned by `user_id`, incrementing `user_session_seq` whenever `mins_since_prev_event IS NULL OR mins_since_prev_event > 30`.
