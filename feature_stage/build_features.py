"""
Build and validate session-level purchase propensity features.

Inputs:
    events.parquet
    sessions.parquet

Outputs:
    features_3.parquet
    features_5.parquet
    features_10.parquet
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb


# ============================================================
# 1. CONFIGURATION
# ============================================================

HERE = Path(__file__).resolve().parent

DATA = HERE.parent / "data" / "processed" / "deduplicated"

SQL = HERE / "sql" / "features.sql"

THRESHOLDS = (3, 5, 10)


# ============================================================
# 2. FEATURE CONFIGURATION
# ============================================================

# Numerical features

NUMERICAL = [

    # Browsing behaviour

    "product_views",
    "listing_views",
    "unique_product_pages",
    "unique_listing_pages",
    "repeat_product_views",
    "homepage_views",
    "account_views",

    # Product engagement

    "thumbnail_clicks",
    "image_clicks",
    "size_selections",
    "colour_selections",
    "unique_sizes_selected",
    "unique_colours_selected",
    "product_information_clicks",

    # Cart behaviour

    "product_added_events",
    "mini_cart_opens",
    "mini_cart_closes",

    # Search behaviour

    "search_clicks",

    # Temporal features

    "elapsed_seconds",
    "max_event_gap_seconds",
    "hour_of_day",
    "day_of_week"
]


# Binary features

BINARY = [
    "cart_viewed",
    "checkout_login",
    "checkout_started",
    "cart_to_checkout",
    "is_weekend"
]


# Categorical features

CATEGORICAL = [
    "first_event_type",
    "last_event_type"
]


# Retain for auditing and sensitivity analysis

AUDIT_ONLY = [
    "is_identified"
]


# Candidate predictors for initial modelling

PREDICTORS = NUMERICAL + BINARY + CATEGORICAL


# ============================================================
# 3. EXPECTED TRAINING DATA COUNTS
# ============================================================

# Based on previous exploratory analysis
# Format: threshold: (eligible sessions, purchasing sessions)

EXPECTED = {
    3: (363722, 2671),
    5: (269415, 2669),
    10: (172469, 2653)
}


# ============================================================
# 4. DATA QUALITY VALIDATION
# ============================================================

def validate(db):
    """
    Validate feature calculations, session eligibility,
    observation windows and potential data leakage.
    """

    def check(label, query):

        failures = db.execute(query).fetchall()[0][0]

        if failures:

            raise ValueError(
                f"{label}: {failures:,}"
            )


    # --------------------------------------------------------
    # 4.1 Check dataset is not empty
    # --------------------------------------------------------

    total = db.execute("""
        SELECT COUNT(*)
        FROM features
    """).fetchall()[0][0]

    if not total:

        raise ValueError(
            "No eligible sessions found."
        )


    # --------------------------------------------------------
    # 4.2 Check duplicate session-threshold combinations
    # --------------------------------------------------------

    for table in (
        "cutoffs",
        "eligibility",
        "features"
    ):

        check(
            f"Duplicate keys in {table}",

            f"""
                SELECT COUNT(*)

                FROM (

                    SELECT
                        token,
                        threshold

                    FROM {table}

                    GROUP BY
                        token,
                        threshold

                    HAVING COUNT(*) > 1
                )
            """
        )


    # --------------------------------------------------------
    # 4.3 Check session and event consistency
    # --------------------------------------------------------

    check(
        "Session and event keys disagree",

        """
            SELECT COUNT(*)

            FROM cutoffs c

            FULL JOIN eligibility a

                USING (token, threshold)

            WHERE c.token IS NULL
                OR a.token IS NULL
        """
    )


    # --------------------------------------------------------
    # 4.4 Check eligible sessions match feature records
    # --------------------------------------------------------

    check(
        "Eligibility mismatch",

        """
            SELECT COUNT(*)

            FROM features f

            FULL JOIN (

                SELECT *

                FROM eligibility

                WHERE reason = 'eligible'

            ) a

            USING (token, threshold)

            WHERE a.token IS NULL
                OR f.token IS NULL

                OR f.cutoff IS DISTINCT FROM a.cutoff
        """
    )


    # --------------------------------------------------------
    # 4.5 Define required columns
    # --------------------------------------------------------

    required = PREDICTORS + AUDIT_ONLY + [

        "token",
        "threshold",
        "cutoff",
        "split",
        "target_purchase",
        "observed_events",
        "cart_additions"
    ]


    # --------------------------------------------------------
    # 4.6 Define automated feature quality checks
    # --------------------------------------------------------

    checks = {

        # Missing values

        "Missing values": " OR ".join(

            f"{column} IS NULL"

            for column in required
        ),


        # Negative numerical feature values

        "Negative values": " OR ".join(

            f"{column} < 0"

            for column in NUMERICAL
        ),


        # Binary features must contain either 0 or 1

        "Invalid flags": " OR ".join(

            f"{column} NOT IN (0, 1)"

            for column in (
                BINARY
                + AUDIT_ONLY
                + ["target_purchase"]
            )
        ),


        # Verify observation window

        "Invalid window": """

            threshold NOT IN (3, 5, 10)

            OR observed_events <> threshold

        """,


        # Validate logical relationships between features

        "Invalid counts": """

            unique_product_pages
                + repeat_product_views > product_views

            OR unique_sizes_selected > size_selections

            OR unique_colours_selected > colour_selections

            OR cart_additions <> product_added_events

            OR (

                cart_to_checkout = 1

                AND (
                    cart_viewed = 0
                    OR checkout_started = 0
                )
            )

        """,


        # Validate temporal features

        "Invalid timing": """

            max_event_gap_seconds > elapsed_seconds

            OR hour_of_day <> HOUR(cutoff)

            OR day_of_week <> ISODOW(cutoff)

            OR is_weekend <>
                (ISODOW(cutoff) >= 6)::INTEGER

        """
    }


    # Execute automated quality checks

    for label, condition in checks.items():

        check(
            label,

            f"""
                SELECT COUNT(*)

                FROM features

                WHERE {condition}
            """
        )


    # --------------------------------------------------------
    # 4.7 Validate chronological splits and target variable
    # --------------------------------------------------------

    check(

        "Invalid split, target or cutoff",

        """

            SELECT COUNT(*)

            FROM features f

            JOIN sessions s

                USING (token)

            JOIN cutoffs c

                USING (token, threshold)

            WHERE c.tied

                OR f.cutoff IS DISTINCT FROM c.cutoff

                OR f.cutoff NOT BETWEEN
                    s.session_start AND s.session_end

                OR s.first_order_time <= f.cutoff

                OR f.target_purchase <> (

                    s.first_order_time > f.cutoff

                    AND s.first_order_time IS NOT NULL

                )::INTEGER

                OR NOT (

                    (
                        f.split = 'train'

                        AND s.session_start >= DATE '2023-04-02'

                        AND s.session_end < DATE '2023-10-01'
                    )

                    OR

                    (
                        f.split = 'validation'

                        AND s.session_start >= DATE '2023-10-01'

                        AND s.session_end < DATE '2023-11-01'
                    )

                    OR

                    (
                        f.split = 'test'

                        AND s.session_start >= DATE '2023-11-01'

                        AND s.session_end < DATE '2023-11-30'
                    )
                )

        """
    )


    # --------------------------------------------------------
    # 4.8 Check for purchase and confirmation leakage
    # --------------------------------------------------------

    check(

        "Early purchase or confirmation",

        """

            SELECT COUNT(*)

            FROM features f

            JOIN normalised_events e

                ON e.token = f.token

                AND e.time <= f.cutoff

            WHERE (

                e.category = 'Purchase'

                AND e.action = 'Order'

            )

            OR e.clean_url LIKE '%/checkout/onepage/success'

        """
    )


    # --------------------------------------------------------
    # Validation completed
    # --------------------------------------------------------

    print(
        f"Validation passed for {total:,} rows "
        f"and {len(PREDICTORS)} predictors."
    )


# ============================================================
# 5. REPORTING AND RECONCILIATION
# ============================================================

def report(db, verify_counts):
    """
    Report session exclusions, dataset sizes and training
    conversion rates.
    """


    # --------------------------------------------------------
    # 5.1 Eligibility and dataset split summaries
    # --------------------------------------------------------

    for title, query in (

        (
            "Eligibility",

            """
                SELECT
                    threshold,
                    reason,
                    COUNT(*)

                FROM eligibility

                GROUP BY 1, 2

                ORDER BY 1, 2
            """
        ),

        (
            "Split sizes",

            """
                SELECT
                    threshold,
                    split,
                    COUNT(*)

                FROM features

                GROUP BY 1, 2

                ORDER BY 1, 2
            """
        )

    ):

        print(f"\n{title}")

        print("-" * 55)

        for k, label, n in db.execute(query).fetchall():

            print(
                f"{k:2}  "
                f"{label:24} "
                f"{n:10,}"
            )


    # --------------------------------------------------------
    # 5.2 Training dataset summary
    # --------------------------------------------------------

    print("\nTraining results")

    print("-" * 75)

    actual = {}

    for k, n, buyers in db.execute("""

        SELECT
            threshold,
            COUNT(*),
            SUM(target_purchase)

        FROM features

        WHERE split = 'train'

        GROUP BY 1

        ORDER BY 1

    """).fetchall():

        actual[k] = (n, buyers)

        print(
            f"{k:2} events | "
            f"{n:,} sessions | "
            f"{buyers:,} purchasing sessions | "
            f"{buyers / n:.4%}"
        )


    # --------------------------------------------------------
    # 5.3 Optional reconciliation against EDA results
    # --------------------------------------------------------

    if verify_counts and actual != EXPECTED:

        raise ValueError(
            f"Training counts differ: "
            f"expected {EXPECTED}, got {actual}"
        )


# ============================================================
# 6. FEATURE ENGINEERING PIPELINE
# ============================================================

def build(data=DATA, *, verify_counts=False):
    """
    Build, validate and export feature datasets.
    """

    data = Path(data).resolve()

    if not data.is_dir():

        raise FileNotFoundError(data)


    # --------------------------------------------------------
    # Create temporary directory for safe exports
    # --------------------------------------------------------

    with TemporaryDirectory(dir=data) as tmp:

        staged = []


        with duckdb.connect() as db:


            # ------------------------------------------------
            # 6.1 Configure DuckDB
            # ------------------------------------------------

            db.execute("SET threads=2")

            db.execute(
                "SET preserve_insertion_order=false"
            )


            # ------------------------------------------------
            # 6.2 Load processed datasets
            # ------------------------------------------------

            for name in ("events", "sessions"):

                path = data / f"{name}.parquet"

                db.read_parquet(
                    str(path)
                ).create_view(name)

                print(f"Loaded {path.name}")


            # ------------------------------------------------
            # 6.3 Execute feature engineering SQL
            # ------------------------------------------------

            print("\nRunning feature engineering SQL...")

            db.execute(
                SQL.read_text(encoding="utf-8")
            )


            # ------------------------------------------------
            # 6.4 Standardise missing interaction counts
            # ------------------------------------------------

            # COUNTIF can return NULL when every comparison
            # is unknown because action fields are missing.
            #
            # For these specific features, no matching
            # interaction is represented as zero.

            optional = [

                "thumbnail_clicks",
                "image_clicks",
                "size_selections",
                "colour_selections",
                "product_information_clicks",

                "mini_cart_opens",
                "mini_cart_closes",

                "search_clicks",

                "cart_viewed",
                "checkout_login",
                "checkout_started"
            ]


            replacements = ", ".join(

                f"COALESCE({column}, 0) AS {column}"

                for column in optional
            )


            db.execute("""

                ALTER TABLE features
                RENAME TO raw_features

            """)


            db.execute(f"""

                CREATE TEMP VIEW features AS

                SELECT * REPLACE (

                    {replacements}

                )

                FROM raw_features

            """)


            # ------------------------------------------------
            # 6.5 Validate engineered features
            # ------------------------------------------------

            print("\nRunning data quality checks...")

            validate(db)


            # ------------------------------------------------
            # 6.6 Generate dataset summaries
            # ------------------------------------------------

            report(db, verify_counts)


            # ------------------------------------------------
            # 6.7 Stage and validate Parquet exports
            # ------------------------------------------------

            print("\nExporting feature datasets...")

            for k in THRESHOLDS:

                path = Path(tmp) / f"features_{k}.parquet"


                # Remove observation count audit field

                rows = db.sql(f"""

                    SELECT * EXCLUDE (observed_events)

                    FROM features

                    WHERE threshold = {k}

                """)


                # Expected number of exported sessions

                expected = db.execute(f"""

                    SELECT COUNT(*)

                    FROM features

                    WHERE threshold = {k}

                """).fetchall()[0][0]


                if not expected:

                    raise ValueError(
                        f"No eligible rows at {k} events"
                    )


                # Export temporary Parquet file

                rows.write_parquet(

                    str(path),

                    compression="zstd"
                )


                # Read exported file for validation

                saved = db.read_parquet(
                    str(path)
                )


                saved_count = db.execute(

                    """
                        SELECT COUNT(*)
                        FROM read_parquet(?)
                    """,

                    [str(path)]

                ).fetchall()[0][0]


                # Validate schema and row count

                if (
                    saved.columns != rows.columns

                    or saved_count != expected
                ):

                    raise ValueError(
                        f"Export check failed for {path.name}"
                    )


                staged.append(path)


        # ----------------------------------------------------
        # 6.8 Replace existing files after validation
        # ----------------------------------------------------

        for path in staged:

            target = data / path.name

            path.replace(target)

            print(f"Saved {target}")


    print("\nFeature engineering pipeline completed successfully.")


# ============================================================
# 7. COMMAND-LINE ENTRY POINT
# ============================================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser(

        description="Build purchase propensity features."
    )


    parser.add_argument(

        "--data",

        type=Path,

        default=DATA,

        help="Directory containing processed Parquet files."
    )


    parser.add_argument(

        "--verify-counts",

        action="store_true",

        help="Compare training counts against audited EDA results."
    )


    args = parser.parse_args()


    build(

        args.data,

        verify_counts=args.verify_counts
    )