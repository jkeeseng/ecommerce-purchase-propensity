"""Build early-session behavioural features for purchase propensity modelling."""

from pathlib import Path

import duckdb


# ------------------------------------------------------------------
# Configuration
# ------------------------------------------------------------------

HERE = Path(__file__).resolve().parent
PROCESSED = HERE.parent / "data" / "processed"
SQL_PATH = HERE / "sql" / "features.sql"

THRESHOLDS = (3, 5, 10)

PREDICTORS = [
    "product_views",
    "listing_views",
    "unique_product_pages",
    "thumbnail_clicks",
    "size_selections",
    "colour_selections",
    "cart_additions",
    "checkout_started",
    "search_clicks",
    "elapsed_seconds",
    "is_identified",
    "hour_of_day",
    "day_of_week",
]


# ------------------------------------------------------------------
# Load processed datasets
# ------------------------------------------------------------------

def load_data(con, data: Path) -> None:
    """Register processed Parquet files as DuckDB views."""

    for name in ("events", "sessions"):

        path = data / f"{name}.parquet"

        if not path.exists():
            raise FileNotFoundError(f"Missing input file: {path}")

        con.read_parquet(str(path)).create_view(name)

        print(f"Loaded {name}.parquet")


# ------------------------------------------------------------------
# Feature engineering
# ------------------------------------------------------------------

def create_features(con) -> None:
    """Execute the feature engineering SQL."""

    if not SQL_PATH.exists():
        raise FileNotFoundError(f"Missing SQL file: {SQL_PATH}")

    sql = SQL_PATH.read_text(encoding="utf-8")

    con.execute(sql)

    print("Feature engineering completed.")


# ------------------------------------------------------------------
# Data quality validation
# ------------------------------------------------------------------

def validate_features(con) -> None:
    """Validate feature integrity before exporting datasets."""

    def scalar(query):
        return con.execute(query).fetchone()[0]

    # Check 1: Verify that features were generated

    total_features = scalar("""
        SELECT COUNT(*)
        FROM features
    """)

    if total_features == 0:
        raise ValueError("No features were generated.")

    # Check 2: Verify eligibility counts

    eligible_sessions = scalar("""
        SELECT COUNT(*)
        FROM eligibility
        WHERE reason = 'eligible'
    """)

    if total_features != eligible_sessions:
        raise ValueError(
            "Feature count does not match eligible session count."
        )

    # Check 3: Verify session matching

    total_cutoffs = scalar("""
        SELECT COUNT(*)
        FROM cutoffs
    """)

    total_eligibility = scalar("""
        SELECT COUNT(*)
        FROM eligibility
    """)

    if total_cutoffs != total_eligibility:
        raise ValueError(
            "Mismatch between cutoffs and eligibility tables."
        )

    # Check 4: Validate observation windows

    invalid_windows = scalar("""
        SELECT COUNT(*)
        FROM features
        WHERE observed_events <> threshold
           OR elapsed_seconds < 0
           OR elapsed_seconds IS NULL
    """)

    if invalid_windows > 0:
        raise ValueError(
            f"Found {invalid_windows} invalid observation windows."
        )

    # Check 5: Detect duplicate session-threshold combinations

    duplicates = scalar("""
        SELECT COUNT(*)
        FROM (
            SELECT
                token,
                threshold
            FROM features
            GROUP BY token, threshold
            HAVING COUNT(*) > 1
        )
    """)

    if duplicates > 0:
        raise ValueError(
            f"Found {duplicates} duplicate session-threshold combinations."
        )

    # Check 6: Validate target variable

    invalid_targets = scalar("""
        SELECT COUNT(*)
        FROM features
        WHERE target_purchase NOT IN (0, 1)
           OR target_purchase IS NULL
    """)

    if invalid_targets > 0:
        raise ValueError(
            f"Found {invalid_targets} invalid target values."
        )

    # Check 7: Check missing predictor values

    null_conditions = " OR ".join(
        f"{column} IS NULL" for column in PREDICTORS
    )

    missing_features = scalar(f"""
        SELECT COUNT(*)
        FROM features
        WHERE {null_conditions}
    """)

    if missing_features > 0:
        raise ValueError(
            f"Found {missing_features} rows with missing predictors."
        )

    # Check 8: Validate dataset partitions

    invalid_splits = scalar("""
        SELECT COUNT(*)
        FROM features
        WHERE split NOT IN ('train', 'validation', 'test')
           OR split IS NULL
    """)

    if invalid_splits > 0:
        raise ValueError(
            f"Found {invalid_splits} invalid dataset partitions."
        )

    print("\nAll data quality checks passed.")
    print(f"Total feature rows: {total_features:,}")


# ------------------------------------------------------------------
# Eligibility summary
# ------------------------------------------------------------------

def print_eligibility_summary(con) -> None:
    """Display session eligibility and exclusion counts."""

    print("\nSESSION ELIGIBILITY SUMMARY")
    print("-" * 60)

    results = con.execute("""
        SELECT
            threshold,
            reason,
            COUNT(*) AS total_sessions
        FROM eligibility
        GROUP BY threshold, reason
        ORDER BY threshold, reason
    """).fetchall()

    print(
        f"{'Threshold':<15}"
        f"{'Reason':<25}"
        f"{'Sessions':>15}"
    )

    for threshold, reason, sessions in results:

        print(
            f"{threshold:<15}"
            f"{reason:<25}"
            f"{sessions:>15,}"
        )


# ------------------------------------------------------------------
# Training dataset summary
# ------------------------------------------------------------------

def print_training_summary(con) -> None:
    """Display conversion rates using training data only."""

    print("\nTRAINING DATA SUMMARY")
    print("-" * 75)

    results = con.execute("""
        SELECT
            threshold,
            is_identified,
            COUNT(*) AS total_sessions,
            SUM(target_purchase) AS purchasing_sessions,
            ROUND(
                100.0 * AVG(target_purchase),
                4
            ) AS conversion_rate
        FROM features
        WHERE split = 'train'
        GROUP BY threshold, is_identified
        ORDER BY threshold, is_identified
    """).fetchall()

    print(
        f"{'Threshold':<12}"
        f"{'Visitor':<15}"
        f"{'Sessions':>15}"
        f"{'Purchases':>15}"
        f"{'Conversion':>15}"
    )

    for threshold, identified, sessions, purchases, rate in results:

        visitor = "Identified" if identified == 1 else "Anonymous"

        print(
            f"{threshold:<12}"
            f"{visitor:<15}"
            f"{sessions:>15,}"
            f"{purchases:>15,}"
            f"{rate:>14.4f}%"
        )


# ------------------------------------------------------------------
# Export feature datasets
# ------------------------------------------------------------------

def export_features(con, data: Path) -> None:
    """Export separate Parquet datasets for each prediction threshold."""

    print("\nEXPORTING FEATURE DATASETS")
    print("-" * 60)

    for threshold in THRESHOLDS:

        features = con.sql(f"""
            SELECT * EXCLUDE (observed_events)
            FROM features
            WHERE threshold = {threshold}
        """)

        output_path = data / f"features_{threshold}.parquet"

        temp_path = output_path.with_suffix(".tmp.parquet")

        features.write_parquet(
            str(temp_path),
            compression="zstd"
        )

        temp_path.replace(output_path)

        print(f"Saved {output_path}")


# ------------------------------------------------------------------
# Main pipeline
# ------------------------------------------------------------------

def build(data: Path = PROCESSED) -> None:
    """Run the complete feature engineering pipeline."""

    with duckdb.connect() as con:

        con.execute("SET threads=2")
        con.execute("SET preserve_insertion_order=false")

        load_data(con, data)

        create_features(con)

        validate_features(con)

        print_eligibility_summary(con)

        print_training_summary(con)

        export_features(con, data)

    print("\nFeature engineering pipeline completed successfully.")


if __name__ == "__main__":

    build()