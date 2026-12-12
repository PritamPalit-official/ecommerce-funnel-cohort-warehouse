"""Unit tests for BigQuery/DuckDB sessionization, grain audit, return rates & Month 0-12 LTV."""

from pathlib import Path
import pandas as pd

from whkit.engine import benchmark_local_partition_pruning, build_warehouse
from whkit.simulate import generate_thelook_tables

BQ_SQL_DIR = Path(__file__).resolve().parent.parent / "sql" / "bigquery"


def _minimal_raw_tables(events_df: pd.DataFrame, items_df: pd.DataFrame) -> dict:
    users_df = pd.DataFrame(
        {
            "id": [1, 2],
            "traffic_source": ["Organic", "Display"],
            "country": ["India", "India"],
            "gender": ["M", "F"],
            "age": [29, 34],
            "created_at": ["2024-01-01 00:00:00", "2024-01-01 00:00:00"],
        }
    )
    products_df = pd.DataFrame(
        {
            "id": [10, 11],
            "category": ["Jeans", "Accessories"],
            "brand": ["TestBrand", "TestBrand"],
            "department": ["Men", "Women"],
            "retail_price": [100.0, 50.0],
            "cost": [40.0, 20.0],
        }
    )
    return {
        "raw_users": users_df,
        "raw_products": products_df,
        "raw_order_items": items_df,
        "raw_events": events_df,
    }


def test_lag_sessionization_splits_at_30_minute_boundary():
    # User 1 has 2 events 30 mins apart (same session) + 1 event 31 mins later (new session)
    events_df = pd.DataFrame(
        {
            "user_id": [1, 1, 1],
            "session_id": ["s_a", "s_a", "s_b"],
            "created_at": [
                "2024-02-01 10:00:00",
                "2024-02-01 10:30:00",  # exactly 30 min gap -> stays in session 1
                "2024-02-01 11:01:00",  # 31 min gap -> splits to session 2
            ],
            "event_type": ["home", "cart", "purchase"],
            "traffic_source": ["Organic", "Organic", "Organic"],
            "browser": ["Chrome", "Chrome", "Chrome"],
        }
    )
    items_df = pd.DataFrame(
        {
            "id": [1],
            "order_id": [100],
            "user_id": [1],
            "product_id": [10],
            "status": ["Complete"],
            "created_at": ["2024-02-01 11:01:00"],
            "sale_price": [100.0],
        }
    )
    con = build_warehouse(_minimal_raw_tables(events_df, items_df))
    sessions = con.execute("SELECT session_id, reached_home, reached_cart, reached_purchase FROM fact_sessions ORDER BY session_start_ts").df()

    assert len(sessions) == 2
    assert sessions.iloc[0]["reached_home"] == 1 and sessions.iloc[0]["reached_cart"] == 1 and sessions.iloc[0]["reached_purchase"] == 0
    assert sessions.iloc[1]["reached_purchase"] == 1


def test_duplicate_deduplication_and_cancelled_returned_exclusion():
    events_df = pd.DataFrame(
        {
            "user_id": [1],
            "session_id": ["s1"],
            "created_at": ["2024-02-01 10:00:00"],
            "event_type": ["purchase"],
            "traffic_source": ["Organic"],
            "browser": ["Chrome"],
        }
    )
    # Row id=1 appears twice (duplicate), id=2 Cancelled, id=3 Returned
    items_df = pd.DataFrame(
        {
            "id": [1, 1, 2, 3],
            "order_id": [101, 101, 102, 103],
            "user_id": [1, 1, 1, 2],
            "product_id": [10, 10, 10, 11],
            "status": ["Complete", "Complete", "Cancelled", "Returned"],
            "created_at": [
                "2024-02-01 10:00:00",
                "2024-02-01 10:00:00",
                "2024-02-02 10:00:00",
                "2024-02-03 10:00:00",
            ],
            "sale_price": [100.0, 100.0, 100.0, 50.0],
        }
    )
    con = build_warehouse(_minimal_raw_tables(events_df, items_df))
    audit = con.execute("SELECT * FROM v_grain_audit").df().iloc[0]
    assert int(audit["duplicate_order_item_rows"]) == 1

    fact = con.execute("SELECT * FROM fact_order_items").df()
    assert len(fact) == 3
    assert fact["realized_net_revenue"].sum() == 100.0
    assert fact["gross_margin"].sum() == 60.0  # 100 sale - 40 cost

    ret = con.execute("SELECT * FROM v_category_return_rates").df()
    acc_row = ret[ret["category"] == "Accessories"].iloc[0]
    assert acc_row["return_rate_pct"] == 100.0


def test_month_0_to_12_cohort_ltv_cumulative_monotonicity(tmp_path: Path):
    tables = generate_thelook_tables(n_users=600, n_products=60, n_sessions=1800, seed=42)
    con = build_warehouse(tables)

    cohort = con.execute("SELECT * FROM v_cohort_retention_ltv").df()
    assert (cohort["month_offset"] >= 0).all() and (cohort["month_offset"] <= 12).all()
    for _, grp in cohort.groupby("cohort_month"):
        assert (grp["cumulative_ltv_margin_per_user"].diff().dropna() >= -1e-6).all()

    bench = benchmark_local_partition_pruning(con, tmp_path / "pq")
    assert 0 < bench["pruned_partition_bytes"] < bench["unpartitioned_parquet_bytes"]
    assert bench["local_bytes_reduction_pct"] > 20.0


def test_bigquery_sql_scripts_contain_required_partition_and_cluster_clauses():
    s1 = (BQ_SQL_DIR / "01_dimensions.sql").read_text(encoding="utf-8")
    s2 = (BQ_SQL_DIR / "02_session_funnel.sql").read_text(encoding="utf-8")
    s3 = (BQ_SQL_DIR / "03_cohort_ltv.sql").read_text(encoding="utf-8")
    assert "PARTITION BY order_date" in s1 and "CLUSTER BY traffic_source, order_status" in s1
    assert "LAG(created_at)" in s2 and "TIMESTAMP_DIFF" in s2
    assert "BETWEEN 0 AND 12" in s3
