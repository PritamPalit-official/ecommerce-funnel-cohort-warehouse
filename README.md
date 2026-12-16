<div align="center">

# E-Commerce Funnel, Cohort Retention & Unit-Economics Warehouse

[![Python CI](https://github.com/PritamPalit-official/ecommerce-funnel-cohort-warehouse/actions/workflows/ci.yml/badge.svg)](https://github.com/PritamPalit-official/ecommerce-funnel-cohort-warehouse/actions/workflows/ci.yml)
![BigQuery](https://img.shields.io/badge/Google%20BigQuery-Standard%20SQL-4285F4?logo=googlecloud&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-Local%20Warehouse%20Mirror-FFF000?logo=duckdb&logoColor=black)
![Streamlit](https://img.shields.io/badge/Streamlit-Product%20Analytics%20UI-FF4B4B?logo=streamlit&logoColor=white)

Dual-engine product-analytics warehouse designed for **`bigquery-public-data.thelook_ecommerce`** on **Google BigQuery Sandbox** (`ecommerce_mart`) with a verified local **DuckDB + Hive-Partitioned Parquet** execution engine, implementing 30-minute `LAG()` clickstream sessionization, step-by-step conversion funnels, duplicate grain auditing, return-adjusted gross margin tracking, and Month 0–12 cumulative LTV cohorts.


**Live Streamlit App:** [https://pritampalit-official-ecommerce-funnel-cohort-warehou-app-gxo6ki.streamlit.app/](https://pritampalit-official-ecommerce-funnel-cohort-warehou-app-gxo6ki.streamlit.app/)
</div>

---

## 1. Star Schema & Warehouse Architecture (`ecommerce_mart`)

| Table / View | Grain & Design | Partitioning & Clustering (BigQuery) |
| --- | --- | --- |
| `dim_users` | `user_id` PK, demographics, `age_group`, `traffic_source`, `signup_date`, `first_order_date` | Dimension table |
| `dim_products` | `product_id` PK, `category`, `brand`, `department`, `retail_price`, `unit_cost` | Dimension table |
| `fact_order_items` | Deduplicated `order_item_id` PK; excludes `Cancelled`/`Returned` from realized revenue & gross margin | `PARTITION BY order_date` · `CLUSTER BY traffic_source, order_status` |
| `fact_sessions` | `LAG()` 30-min inactivity timeout sessionization (`Home` → `Product` → `Cart` → `Purchase`) | `PARTITION BY session_date` · `CLUSTER BY traffic_source, browser` |
| `v_category_return_rates` | Tracks `Returned` and `Cancelled` item shares separately by `category` and `department` | Analytical view |
| `v_cohort_retention_ltv` | Triangular Month `0–12` retention % and cumulative net-margin LTV per buyer | Analytical view |
| `v_channel_ltv_6m` | Ranks acquisition channels by **6-month cumulative net-margin LTV** vs. first-order margin | Analytical view |

---

## 2. Verified Local Execution Output (`thelook_ecommerce`-Schema Verification)

> *Note:* Local tests and benchmarks run on a deterministic `100,066`-event / `13,397`-order-item `thelook_ecommerce`-schema dataset in DuckDB (`whkit/simulate.py`) so CI runs offline. Run `python -m scripts.run_bigquery --project YOUR_GCP_PROJECT_ID` to materialize `ecommerce_mart` and measure live GCP bytes scanned against BigQuery public tables (`bigquery-public-data.thelook_ecommerce`).

- **Raw Grain Audit (`v_grain_audit`):** Audited **`13,397`** raw order items → caught and deduplicated **`12`** duplicate `order_item_id` records (`QUALIFY ROW_NUMBER() = 1`).
- **30-Min Clickstream Sessionization (`fact_sessions`):** Grouped **`100,066`** clickstream events into **`44,992`** clean user sessions via `LAG()` + cumulative timeout sequence.
- **Funnel Bottleneck (`v_funnel_conversion`):** Desktop browsers (`Safari`: **57.22%**, `Chrome`: **56.77%**, `Firefox`: **56.21%**) converted **Cart → Purchase** cleanly, whereas Mobile browsers dropped sharply (`Safari Mobile`: **33.33%**, `Chrome Mobile`: **32.66%**; overall CVR `8.86%–9.18%` vs. `19.20%–19.77%` desktop).
- **Channel Ranking by 6-Month Net-Margin LTV (`v_channel_ltv_6m`):**
  - `Organic`: **`$117.98`** M6 cumulative margin/buyer (`$66.50` M0)
  - `Email`: **`$109.38`** (`$64.94` M0)
  - `Search`: **`$99.77`** (`$65.92` M0)
  - `Facebook`: **`$94.98`** (`$66.42` M0)
  - `Display`: **`$84.21`** (`$64.82` M0)
- **Local Partition Pruning Benchmark (`data/warehouse_parquet`):** Querying a 3-month `Complete` slice cut Parquet bytes read from **`353,915` bytes** (`345.6 KB` unpartitioned) to **`86,315` bytes** (`84.3 KB` partitioned + status pruned) — a **`75.61%`** byte reduction.

| Browser Funnel & 6M Channel LTV | Month 0–12 Retention & LTV Curve | Category Returns & Pruning |
| :---: | :---: | :---: |
| ![Funnel and Channel LTV](images/funnel_conversion_analysis.png) | ![Cohort Retention Heatmap](images/cohort_retention_ltv.png) | ![Returns and Pruning Benchmark](images/category_returns_and_pruning.png) |

---

## 3. Repository Structure & How to Run

```text
ecommerce-funnel-cohort-warehouse/
├── sql/
│   ├── bigquery/
│   │   ├── 01_dimensions.sql        # dim_users, dim_products, fact_order_items (partitioned/clustered) & audit views
│   │   ├── 02_session_funnel.sql    # 30-min LAG() fact_sessions & v_funnel_conversion
│   │   ├── 03_cohort_ltv.sql        # Month 0-12 cohort retention, LTV & channel ranking views
│   │   └── 04_cost_benchmark.sql    # Unpartitioned vs partitioned/clustered dry-run benchmark queries
│   └── duckdb/warehouse.sql         # Local executable mirror for offline testing
├── whkit/                           # Python simulation, DuckDB engine, Parquet pruning benchmark & chart pipeline
├── scripts/run_bigquery.py          # Live Google BigQuery executor + dry-run bytes_processed tracker
├── docs/
│   ├── DECISIONS.md
│   └── query_cost_benchmark.md
├── tests/test_warehouse.py          # Unit tests (30-min LAG split boundary, dupes, return exclusions, LTV monotonicity)
└── app.py                           # Interactive Streamlit Product Analytics dashboard
```

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

# 1. Run unit tests
python -m pytest -q

# 2. Run local DuckDB warehouse pipeline & generate visuals
python -m whkit.pipeline

# 3. Launch interactive Streamlit explorer
streamlit run app.py

# 4. Run on live Google BigQuery Sandbox (once gcloud ADC / service account is authenticated)
python -m scripts.run_bigquery --project YOUR_GCP_PROJECT_ID
```
