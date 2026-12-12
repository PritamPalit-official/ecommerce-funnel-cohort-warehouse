# Query Cost Benchmark: Public Unpartitioned vs. `ecommerce_mart` Partitioned & Clustered

## 1. Local Offline Benchmark (Measured via DuckDB + Hive-Partitioned Parquet)
Measured on the verified local `44,992`-session / `13,385`-deduplicated-order-item simulation (`query slice: 2024-01 to 2024-03, order_status='Complete'`):
- **Unpartitioned Parquet Full Scan:** `353,915 bytes` (`345.6 KB`)
- **Partitioned (`order_month`) + Status-Pruned Scan:** `86,315 bytes` (`84.3 KB`)
- **Measured Local Scan Reduction:** **`75.61%` fewer bytes read**

---

## 2. Live Google BigQuery Sandbox Dry-Run Benchmark
Once authenticated to Google Cloud (`gcloud auth application-default login` or service account key), execute:

```bash
python -m scripts.run_bigquery --project YOUR_GCP_PROJECT_ID
```

This runs `sql/bigquery/01_dimensions.sql` → `03_cohort_ltv.sql` to materialize `ecommerce_mart`, then dry-runs `sql/bigquery/04_cost_benchmark.sql` (`QueryJobConfig(dry_run=True, use_query_cache=False)`) to record exact GCP `total_bytes_processed` for:
- **Query A (Unpartitioned):** `bigquery-public-data.thelook_ecommerce.order_items` joined with `users`
- **Query B (Partitioned + Clustered):** `ecommerce_mart.fact_order_items` (`PARTITION BY order_date`, `CLUSTER BY traffic_source, order_status`)

Output is automatically written to `assets/bigquery_benchmark.json`.
