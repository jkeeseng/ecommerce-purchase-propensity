"""Remove exact duplicate page views while preserving customer interactions."""

from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb


# ------------------------------------------------------------------
# Configuration
# ------------------------------------------------------------------

HERE = Path(__file__).resolve().parent

DATA = HERE.parent / "data" / "processed"


# ------------------------------------------------------------------
# Data quality audit
# ------------------------------------------------------------------

def audit(db, table):
    """Calculate reconciliation metrics."""

    return db.execute(f"""
        SELECT
            COUNT(*),

            COUNT(DISTINCT token),

            COUNTIF(type = 'product-added'),

            COUNTIF(
                category = 'Purchase'
                AND action = 'Order'
            ),

            COUNTIF(
                category IS NOT NULL
                OR action IS NOT NULL
            )

        FROM {table}
    """).fetchone()


# ------------------------------------------------------------------
# Deduplication pipeline
# ------------------------------------------------------------------

def build(data=DATA):

    output = data / "deduplicated"

    output.mkdir(exist_ok=True)

    target = output / "events.parquet"

    with TemporaryDirectory(dir=output) as tmp:

        staged = Path(tmp) / "events.parquet"

        with duckdb.connect() as db:

            # Configure DuckDB

            db.execute("SET threads=2")

            db.execute("SET preserve_insertion_order=false")

            # Load original processed events

            db.read_parquet(
                str(data / "events.parquet")
            ).create_view("events")

            # Execute deduplication SQL

            sql_path = HERE / "sql" / "deduplicate.sql"

            db.execute(sql_path.read_text())

            # Save temporary deduplicated dataset

            db.table("cleaned").write_parquet(
                str(staged),
                compression="zstd"
            )

            # Read exported dataset for validation

            db.read_parquet(
                str(staged)
            ).create_view("result")

            # Compare before and after

            before = audit(db, "events")

            after = audit(db, "result")

            # Validate event counts and protected metrics

            if (
                not 0 < after[0] <= before[0]
                or before[1:] != after[1:]
            ):

                raise ValueError(
                    f"Audit failed: {before} -> {after}"
                )

        # Replace output only after successful validation

        staged.replace(target)

    # Display results

    print(f"Events: {before[0]:,} -> {after[0]:,}")

    print(f"Removed: {before[0] - after[0]:,}")

    print(
        f"Sessions: {after[1]:,}, "
        f"cart additions: {after[2]:,}, "
        f"purchase signals: {after[3]:,}"
    )

    return target


if __name__ == "__main__":

    build()