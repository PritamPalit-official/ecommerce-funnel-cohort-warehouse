"""Execute BigQuery DDL scripts and measure real dry-run bytes scanned on Google Cloud BigQuery."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from google.cloud import bigquery

SQL_DIR = Path(__file__).resolve().parent.parent / "sql" / "bigquery"
OUT_PATH = Path(__file__).resolve().parent.parent / "assets" / "bigquery_benchmark.json"


def split_statements(sql_text: str):
    return [stmt.strip() for stmt in sql_text.split(";") if stmt.strip() and not stmt.strip().startswith("--")]


def run_bigquery_warehouse(project_id: str, benchmark_only: bool = False) -> dict:
    """Build ecommerce_mart in Google BigQuery and measure dry-run bytes processed."""
    client = bigquery.Client(project=project_id)

    if not benchmark_only:
        for fname in ("01_dimensions.sql", "02_session_funnel.sql", "03_cohort_ltv.sql"):
            sql_text = (SQL_DIR / fname).read_text(encoding="utf-8")
            print(f"Running {fname}...")
            job = client.query(sql_text)
            job.result()

    bench_sql = (SQL_DIR / "04_cost_benchmark.sql").read_text(encoding="utf-8")
    queries = split_statements(bench_sql)
    labels = ["unpartitioned_public_scan", "partitioned_clustered_mart_scan"]
    results = {}
    for label, q in zip(labels, queries):
        cfg = bigquery.QueryJobConfig(dry_run=True, use_query_cache=False)
        dry_job = client.query(q, job_config=cfg)
        results[label] = int(dry_job.total_bytes_processed)
        print(f"{label}: {results[label]:,} bytes")

    u = results["unpartitioned_public_scan"]
    p = results["partitioned_clustered_mart_scan"]
    results["bytes_reduction_pct"] = round(100.0 * (1.0 - p / max(u, 1)), 2)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"BigQuery bytes reduction: {results['bytes_reduction_pct']}%")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run E-Commerce Mart on Google BigQuery Sandbox")
    parser.add_argument("--project", required=True, help="Google Cloud Project ID")
    parser.add_argument("--benchmark-only", action="store_true", help="Only dry-run query cost benchmark")
    args = parser.parse_args()
    run_bigquery_warehouse(args.project, benchmark_only=args.benchmark_only)
