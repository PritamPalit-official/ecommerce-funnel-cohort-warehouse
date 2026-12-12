"""Local DuckDB warehouse builder and Hive-partitioned Parquet scan benchmark."""

from __future__ import annotations

from pathlib import Path
from typing import Dict
import duckdb
import pandas as pd

SQL_PATH = Path(__file__).resolve().parent.parent / "sql" / "duckdb" / "warehouse.sql"


def build_warehouse(
    tables: Dict[str, pd.DataFrame],
    db_path: str = ":memory:",
    sql_path: Path = SQL_PATH,
) -> duckdb.DuckDBPyConnection:
    """Load raw tables into DuckDB and execute Star Schema, sessionization & cohort views."""
    con = duckdb.connect(db_path)
    for name, df in tables.items():
        con.register(f"tmp_{name}", df)
        con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM tmp_{name}")
        con.unregister(f"tmp_{name}")
    con.execute(Path(sql_path).read_text(encoding="utf-8"))
    return con


def benchmark_local_partition_pruning(
    con: duckdb.DuckDBPyConnection,
    parquet_dir: Path,
) -> Dict[str, object]:
    """Compare full unpartitioned Parquet scan vs Hive-partitioned/pruned scan locally."""
    parquet_dir = Path(parquet_dir)
    unpart_path = parquet_dir / "unpartitioned_order_items.parquet"
    part_dir = parquet_dir / "partitioned_order_items"
    unpart_path.parent.mkdir(parents=True, exist_ok=True)
    part_dir.mkdir(parents=True, exist_ok=True)

    con.execute(f"COPY fact_order_items TO '{unpart_path.as_posix()}' (FORMAT PARQUET)")
    con.execute(
        f"""
        COPY (
            SELECT *, strftime(order_date, '%Y-%m') AS order_month
            FROM fact_order_items
        ) TO '{part_dir.as_posix()}'
        (FORMAT PARQUET, PARTITION_BY (order_month, order_status), OVERWRITE_OR_IGNORE 1)
        """
    )

    unpart_bytes = int(unpart_path.stat().st_size)
    # Query target slice: 2024-01..2024-03 and order_status='Complete'
    target_months = {"order_month=2024-01", "order_month=2024-02", "order_month=2024-03"}
    pruned_bytes = sum(
        f.stat().st_size
        for f in part_dir.rglob("*.parquet")
        if any(m in f.parts for m in target_months) and "order_status=Complete" in f.parts
    )
    reduction_pct = round(100.0 * (1.0 - pruned_bytes / max(unpart_bytes, 1)), 2)

    return {
        "unpartitioned_parquet_bytes": unpart_bytes,
        "pruned_partition_bytes": int(pruned_bytes),
        "local_bytes_reduction_pct": reduction_pct,
        "query_slice": "2024-01 to 2024-03, order_status='Complete'",
    }
