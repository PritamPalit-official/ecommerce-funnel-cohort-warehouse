"""Run local warehouse pipeline, export charts, and save JSON readout snapshot."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

from whkit.config import N_PRODUCTS, N_SESSIONS, N_USERS, SEED
from whkit.engine import benchmark_local_partition_pruning, build_warehouse
from whkit.simulate import generate_thelook_tables

BASE_DIR = Path(__file__).resolve().parent.parent
IMG_DIR = BASE_DIR / "images"
ASSETS_DIR = BASE_DIR / "assets"
PARQUET_DIR = BASE_DIR / "data" / "warehouse_parquet"


def save_warehouse_charts(
    funnel_df: pd.DataFrame,
    cohort_df: pd.DataFrame,
    returns_df: pd.DataFrame,
    channel_ltv_df: pd.DataFrame,
    pruning_bench: Dict[str, object],
) -> None:
    """Generate 3 publication PNG charts from verified local SQL warehouse views."""
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", palette="deep")

    # 1. Funnel Conversion Analysis by Browser & Channel
    browser_agg = (
        funnel_df.groupby("browser", as_index=False)[["total_sessions", "product_sessions", "cart_sessions", "purchase_sessions"]]
        .sum()
    )
    browser_agg["Product %"] = 100.0 * browser_agg["product_sessions"] / browser_agg["total_sessions"]
    browser_agg["Cart % (of Prod)"] = 100.0 * browser_agg["cart_sessions"] / browser_agg["product_sessions"]
    browser_agg["Purchase % (of Cart)"] = 100.0 * browser_agg["purchase_sessions"] / browser_agg["cart_sessions"]
    browser_agg = browser_agg.sort_values("Purchase % (of Cart)", ascending=False)

    fig, axes = plt.subplots(1, 2, figsize=(13.5, 4.8))
    b_long = browser_agg.melt(
        id_vars="browser",
        value_vars=["Product %", "Cart % (of Prod)", "Purchase % (of Cart)"],
        var_name="Funnel Step",
        value_name="Conversion (%)",
    )
    sns.barplot(data=b_long, x="browser", y="Conversion (%)", hue="Funnel Step", ax=axes[0])
    axes[0].set_title("Step-by-Step Conversion Funnel by Browser (Mobile Drop-Off)", fontweight="bold")
    axes[0].tick_params(axis="x", rotation=15)

    sns.barplot(data=channel_ltv_df, x="traffic_source", y="m6_cumulative_ltv_margin", ax=axes[1], color="#16a34a")
    axes[1].set_title("Acquisition Channel Ranking by 6-Month Net-Margin LTV ($/Buyer)", fontweight="bold")
    axes[1].set_ylabel("6M Cumulative Net-Margin LTV ($)")
    for c in axes[1].containers:
        axes[1].bar_label(c, fmt="$%.1f", fontsize=8.5)
    plt.tight_layout()
    fig.savefig(IMG_DIR / "funnel_conversion_analysis.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    # 2. Triangular Cohort Retention Heatmap + Cumulative LTV Curve
    piv_ret = cohort_df.pivot(index="cohort_month", columns="month_offset", values="retention_pct")
    # Keep first 12 cohorts cleanly for readability
    piv_ret_plot = piv_ret.iloc[:12]
    piv_ret_plot.index = [str(idx)[:7] for idx in piv_ret_plot.index]

    fig, axes = plt.subplots(1, 2, figsize=(14.5, 5.2))
    sns.heatmap(piv_ret_plot, annot=True, fmt=".1f", cmap="YlGnBu", cbar_kws={"label": "Retention %"}, ax=axes[0], annot_kws={"size": 7})
    axes[0].set_title("Month 0-12 Triangular Retention Matrix (%)", fontweight="bold")
    axes[0].set_xlabel("Months Since First Order")
    axes[0].set_ylabel("Cohort Month")

    avg_ltv = cohort_df.groupby("month_offset", as_index=False)["cumulative_ltv_margin_per_user"].mean()
    axes[1].plot(avg_ltv["month_offset"], avg_ltv["cumulative_ltv_margin_per_user"], marker="o", linewidth=2.4, color="#2563eb")
    axes[1].set_title("Average Cumulative Net-Margin LTV Curve (Month 0-12)", fontweight="bold")
    axes[1].set_xlabel("Months Since First Order")
    axes[1].set_ylabel("Cumulative Margin per Buyer ($)")
    plt.tight_layout()
    fig.savefig(IMG_DIR / "cohort_retention_ltv.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    # 3. Category Return Rates & Local Partition Pruning Benchmark
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    cat_agg = returns_df.groupby("category", as_index=False)[["returned_items", "total_items"]].sum()
    cat_agg["return_rate_pct"] = 100.0 * cat_agg["returned_items"] / cat_agg["total_items"]
    ret_sorted = cat_agg.sort_values("return_rate_pct", ascending=True).reset_index(drop=True)
    axes[0].barh(ret_sorted["category"], ret_sorted["return_rate_pct"], color="#ea580c")
    axes[0].set_title("Return Rate (%) by Category (Excluded from Net Rev)", fontweight="bold")
    axes[0].set_xlabel("Return Rate (%)")
    for i, v in enumerate(ret_sorted["return_rate_pct"].values):
        axes[0].text(v + 0.3, i, f"{v:.1f}%", va="center", fontsize=8.5, fontweight="bold")
    axes[0].set_xlim(0, ret_sorted["return_rate_pct"].max() * 1.20)

    u_kb = pruning_bench["unpartitioned_parquet_bytes"] / 1024.0
    p_kb = pruning_bench["pruned_partition_bytes"] / 1024.0
    axes[1].bar(["Unpartitioned Full Scan", "Partition + Status Pruned"], [u_kb, p_kb], color=["#dc2626", "#16a34a"])
    axes[1].set_title(f"Local Partition Pruning Benchmark (-{pruning_bench['local_bytes_reduction_pct']}% Bytes)", fontweight="bold")
    axes[1].set_ylabel("Parquet Bytes Scanned (KB)")
    for i, val in enumerate([u_kb, p_kb]):
        axes[1].text(i, val + max(u_kb, p_kb) * 0.03, f"{val:,.1f} KB", ha="center", fontweight="bold")
    axes[1].set_ylim(0, max(u_kb, p_kb) * 1.22)
    plt.tight_layout()
    fig.savefig(IMG_DIR / "category_returns_and_pruning.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def run_pipeline(
    n_users: int = N_USERS,
    n_products: int = N_PRODUCTS,
    n_sessions: int = N_SESSIONS,
    seed: int = SEED,
) -> Dict[str, object]:
    """Execute local DuckDB warehouse pipeline, generate charts & snapshot JSON."""
    tables = generate_thelook_tables(n_users=n_users, n_products=n_products, n_sessions=n_sessions, seed=seed)
    con = build_warehouse(tables)

    audit = con.execute("SELECT * FROM v_grain_audit").df().iloc[0].to_dict()
    returns_df = con.execute("SELECT * FROM v_category_return_rates").df()
    funnel_df = con.execute("SELECT * FROM v_funnel_conversion").df()
    cohort_df = con.execute("SELECT * FROM v_cohort_retention_ltv").df()
    channel_ltv_df = con.execute("SELECT * FROM v_channel_ltv_6m").df()
    sessions_count = int(con.execute("SELECT COUNT(*) FROM fact_sessions").fetchone()[0])
    pruning_bench = benchmark_local_partition_pruning(con, PARQUET_DIR)

    save_warehouse_charts(funnel_df, cohort_df, returns_df, channel_ltv_df, pruning_bench)

    cohort_json = cohort_df.assign(cohort_month=lambda d: d["cohort_month"].astype(str)).to_dict(orient="records")
    summary = {
        "execution_mode": "local_duckdb_synthetic_thelook_schema",
        "grain_audit": {k: int(v) for k, v in audit.items()},
        "raw_events_rows": int(len(tables["raw_events"])),
        "sessionized_rows": sessions_count,
        "local_pruning_benchmark": pruning_bench,
        "channel_ltv_6m": channel_ltv_df.to_dict(orient="records"),
        "category_return_rates": returns_df.to_dict(orient="records"),
        "funnel_conversion": funnel_df.to_dict(orient="records"),
        "cohort_retention_ltv": cohort_json,
    }

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    (ASSETS_DIR / "readout_snapshot.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    con.close()

    print(
        f"Events: {summary['raw_events_rows']:,} -> Sessions: {sessions_count:,} | "
        f"Dup items caught: {summary['grain_audit']['duplicate_order_item_rows']} | "
        f"Local pruning reduction: {pruning_bench['local_bytes_reduction_pct']}%"
    )
    return summary


if __name__ == "__main__":
    run_pipeline()
