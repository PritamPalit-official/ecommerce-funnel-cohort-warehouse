"""Interactive Streamlit E-Commerce Funnel, Cohort Retention & Unit-Economics Dashboard."""

from __future__ import annotations

import json
from pathlib import Path
import pandas as pd
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
SNAPSHOT = BASE_DIR / "assets" / "readout_snapshot.json"

st.set_page_config(
    page_title="E-Commerce Funnel & Cohort LTV Warehouse",
    page_icon="🛒",
    layout="wide",
)


@st.cache_data
def load_snapshot() -> dict:
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


data = load_snapshot()

st.title("E-Commerce Funnel, Cohort Retention & Unit-Economics Warehouse")
st.caption(
    "BigQuery Standard SQL + DuckDB Star Schema · 30-min LAG() clickstream sessionization · "
    "Month 0–12 Net-Margin LTV cohorts & return-rate isolation."
)

audit = data["grain_audit"]
pruning = data["local_pruning_benchmark"]

k1, k2, k3, k4 = st.columns(4)
k1.metric("Clickstream Events", f"{data['raw_events_rows']:,}", f"{data['sessionized_rows']:,} 30-min sessions")
k2.metric("Order Items Audited", f"{audit['raw_order_item_rows']:,}", f"{audit['duplicate_order_item_rows']} duplicates removed")
k3.metric("Top 6M LTV Channel", data["channel_ltv_6m"][0]["traffic_source"], f"${data['channel_ltv_6m'][0]['m6_cumulative_ltv_margin']:.2f} / buyer")
k4.metric("Local Partition Pruning", f"-{pruning['local_bytes_reduction_pct']}% bytes", "3-month Complete slice")

tab_funnel, tab_cohort, tab_returns, tab_bench = st.tabs(
    [
        "1. Conversion Funnel by Browser & Channel",
        "2. Month 0-12 Cohort Retention & LTV",
        "3. Category Return Rates & Margin",
        "4. BigQuery & Partition Cost Benchmark",
    ]
)

with tab_funnel:
    f_df = pd.DataFrame(data["funnel_conversion"])
    sources = sorted(f_df["traffic_source"].unique())
    sel_src = st.multiselect("Filter Traffic Source", sources, default=sources)
    sub = f_df[f_df["traffic_source"].isin(sel_src)]
    b_df = sub.groupby("browser", as_index=False)[["total_sessions", "product_sessions", "cart_sessions", "purchase_sessions"]].sum()
    b_df["Cart->Purchase %"] = (100.0 * b_df["purchase_sessions"] / b_df["cart_sessions"]).round(2)
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Cart-to-Purchase Rate by Browser (%)")
        st.bar_chart(b_df.set_index("browser")["Cart->Purchase %"])
    with c2:
        st.subheader("Detailed Funnel Slice Table")
        st.dataframe(sub, use_container_width=True)

with tab_cohort:
    st.subheader("Acquisition Channels Ranked by 6-Month Net-Margin LTV")
    ch_df = pd.DataFrame(data["channel_ltv_6m"])
    st.dataframe(ch_df, use_container_width=True)
    st.subheader("Month 0-12 Triangular Retention Matrix (%)")
    coh_df = pd.DataFrame(data["cohort_retention_ltv"])
    piv = coh_df.pivot(index="cohort_month", columns="month_offset", values="retention_pct")
    st.dataframe(piv, use_container_width=True)

with tab_returns:
    st.subheader("Category Return & Cancellation Tracking (Excluded from Realized Net Revenue)")
    ret_df = pd.DataFrame(data["category_return_rates"])
    st.dataframe(ret_df, use_container_width=True)

with tab_bench:
    st.subheader("Local Hive-Partitioned Parquet Benchmark & BigQuery Dry-Run SQL")
    st.json(pruning)
    st.info(
        "To measure live bytes scanned on Google Cloud BigQuery against `bigquery-public-data.thelook_ecommerce` "
        "(~2.4M events, ~180k order items), run: `python -m scripts.run_bigquery --project YOUR_GCP_PROJECT_ID`."
    )
