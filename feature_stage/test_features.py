import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from build_features import build


# ------------------------------------------------------------------
# Create synthetic customer sessions
# ------------------------------------------------------------------

def make_sample(db, folder):

    # Define six imaginary shopping sessions
    # The number represents the event when an order occurs

    db.execute("""
        CREATE TEMP TABLE sample AS

        SELECT *
        FROM (
            VALUES
                ('A', 8),
                ('B', NULL),
                ('C', 4),
                ('D', NULL),
                ('E', NULL),
                ('F', NULL)
        ) AS t(token, order_event)
    """)

    # Generate ten events for each session

    db.sql("""
        SELECT
            token,

            TIMESTAMP '2023-05-01'
            + INTERVAL '1 second' *

            CASE
                WHEN token = 'E' AND i = 6 THEN 5
                ELSE i
            END AS "time",

            CASE
                WHEN token = 'D' AND i = 7
                THEN 'product-added'

                WHEN i = order_event
                THEN 'event'

                ELSE 'product'
            END AS type,

            '/shirt' AS url,

            CASE
                WHEN i = order_event
                THEN 'Purchase'
            END AS category,

            CASE
                WHEN i = order_event
                THEN 'Order'
            END AS action,

            CASE
                WHEN token = 'D' AND i >= 7
                THEN 'user_D'
            END AS userId

        FROM sample

        CROSS JOIN range(1, 11) AS events(i)

    """).write_parquet(
        str(folder / "events.parquet")
    )

    # Generate synthetic session outcomes

    db.sql("""
        SELECT
            token,

            TIMESTAMP '2023-05-01 00:00:01'
                AS session_start,

            TIMESTAMP '2023-05-01 00:00:10'
                AS session_end,

            CASE
                WHEN token = 'F'
                THEN 'uncertain'

                WHEN order_event IS NULL
                THEN 'no_order_observed'

                ELSE 'order_observed'
            END AS order_status,

            0 AS missing_id_signals,

            0 AS unresolved_signals,

            TIMESTAMP '2023-05-01'
                + order_event * INTERVAL '1 second'
                AS first_order_time

        FROM sample

    """).write_parquet(
        str(folder / "sessions.parquet")
    )


# ------------------------------------------------------------------
# Feature engineering tests
# ------------------------------------------------------------------

class TestFeatures(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        cls.rows = {}

        with TemporaryDirectory() as tmp, duckdb.connect() as db:

            folder = Path(tmp)

            # Create synthetic datasets

            make_sample(db, folder)

            # Run our actual feature engineering pipeline

            build(folder)

            # Retrieve generated features

            for k in (3, 5, 10):

                table = db.read_parquet(
                    str(folder / f"features_{k}.parquet")
                )

                data = table.project(
                    "token, target_purchase, "
                    "cart_additions, is_identified"
                ).fetchall()

                cls.rows[k] = {
                    t: (y, cart, known)
                    for t, y, cart, known in data
                }

    # --------------------------------------------------------------
    # Test 1: Purchase after prediction point
    # --------------------------------------------------------------

    def test_later_order(self):

        self.assertEqual(
            self.rows[5]["A"][0], 1
        )

        self.assertNotIn(
            "A", self.rows[10]
        )

    # --------------------------------------------------------------
    # Test 2: Customer never purchases
    # --------------------------------------------------------------

    def test_no_order(self):

        self.assertEqual(
            self.rows[5]["B"][0], 0
        )

    # --------------------------------------------------------------
    # Test 3: Purchase before prediction point
    # --------------------------------------------------------------

    def test_early_order(self):

        self.assertEqual(
            self.rows[3]["C"][0], 1
        )

        self.assertNotIn(
            "C", self.rows[5]
        )

    # --------------------------------------------------------------
    # Test 4: Prevent future information leakage
    # --------------------------------------------------------------

    def test_no_future_information(self):

        self.assertEqual(
            self.rows[5]["D"], (0, 0, 0)
        )

        self.assertEqual(
            self.rows[10]["D"], (0, 1, 1)
        )

    # --------------------------------------------------------------
    # Test 5: Identical timestamps at prediction boundary
    # --------------------------------------------------------------

    def test_tied_timestamps(self):

        self.assertNotIn(
            "E", self.rows[5]
        )

        self.assertIn(
            "E", self.rows[10]
        )

    # --------------------------------------------------------------
    # Test 6: Uncertain purchase outcomes
    # --------------------------------------------------------------

    def test_uncertain_order(self):

        for k in (3, 5, 10):

            self.assertNotIn(
                "F", self.rows[k]
            )


# ------------------------------------------------------------------
# Execute tests
# ------------------------------------------------------------------

if __name__ == "__main__":

    unittest.main(verbosity=2)