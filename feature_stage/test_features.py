"""
Unit tests for the purchase propensity feature engineering pipeline.
"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

if __package__:
    from .build_features import build, PREDICTORS
else:
    from build_features import build, PREDICTORS


# ============================================================
# 1. CREATE SYNTHETIC CUSTOMER SESSIONS
# ============================================================

def make_sample(db, folder):

    # Create imaginary customer sessions

    db.execute("""

        CREATE TABLE sample (
            token VARCHAR,
            order_event INTEGER,
            start_at TIMESTAMP
        )

    """)


    # Custom dates for testing chronological splits,
    # weekends and dataset boundaries

    dates = {

        "K": "2023-10-07",
        "L": "2023-11-06",

        "M": "2023-09-30 23:59:55",
        "N": "2023-04-01",

        "O": "2023-10-31 23:59:55",
        "P": "2023-11-30"
    }


    # Event number at which a purchase occurs

    orders = {

        "A": 8,
        "C": 4,
        "Q": 5
    }


    # Generate 20 synthetic customer sessions

    db.executemany(

        "INSERT INTO sample VALUES (?, ?, ?)",

        [
            (
                token,
                orders.get(token),
                dates.get(token, "2023-05-01")
            )

            for token in "ABCDEFGHIJKLMNOPQRST"
        ]
    )


    # ========================================================
    # 2. GENERATE SYNTHETIC EVENTS
    # ========================================================

    # By default, each session contains ten product views
    # occurring one second apart.

    db.execute("""

        CREATE TABLE clicks AS

        SELECT
            token,
            i,

            start_at + INTERVAL '1 second' *

            CASE

                -- Tie across prediction boundary

                WHEN token = 'E' AND i = 6
                THEN 5

                -- Ties within observation window

                WHEN token = 'I' AND i IN (2, 5)
                THEN i - 1

                -- Longer customer inactivity gap

                WHEN token = 'K' AND i >= 4
                THEN i + 9

                ELSE i

            END AS "time",

            'product' AS type,
            '/shirt' AS url,

            NULL::VARCHAR AS category,
            NULL::VARCHAR AS action,
            NULL::VARCHAR AS name,
            NULL::VARCHAR AS userId

        FROM sample

        CROSS JOIN range(1, 11) AS r(i)

        -- Session T only contains three events

        WHERE token <> 'T'
            OR i <= 3

    """)


    # ========================================================
    # 3. HELPER FUNCTION TO CUSTOMISE CUSTOMER EVENTS
    # ========================================================

    def event(
        token,
        i,
        kind,
        url=None,
        category=None,
        action=None,
        name=None
    ):

        db.execute("""

            UPDATE clicks

            SET
                type = ?,
                url = ?,
                category = ?,
                action = ?,
                name = ?

            WHERE token = ?
                AND i = ?

        """, [

            kind,
            url,
            category,
            action,
            name,
            token,
            i
        ])


    # ========================================================
    # 4. DEFINE CUSTOMER BEHAVIOURS
    # ========================================================

    # --------------------------------------------------------
    # Sessions A, C and Q: Purchase events
    # --------------------------------------------------------

    for token, i in orders.items():

        event(
            token,
            i,
            "event",
            None,
            "Purchase",
            "Order",
            "123"
        )


    # --------------------------------------------------------
    # Session D: Future cart addition and identification
    # --------------------------------------------------------

    event(
        "D",
        7,
        "product-added"
    )

    db.execute("""

        UPDATE clicks

        SET userId = 'user_D'

        WHERE token = 'D'
            AND i >= 7

    """)


    # --------------------------------------------------------
    # Session G: Early order confirmation
    # --------------------------------------------------------

    event(
        "G",
        5,
        "checkout",
        "/checkout/onepage/success/?id=123"
    )


    # --------------------------------------------------------
    # Session H: Browsing behaviour and URL cleaning
    # --------------------------------------------------------

    event("H", 1, "homepage", "/")

    event("H", 2, "listing", "/sale?page=1")

    event("H", 3, "listing", "/sale#top")

    event("H", 4, "product", "/shirt?campaign=x")

    event("H", 5, "product", "/shirt/#details")

    event("H", 6, "account", "/account")


    # --------------------------------------------------------
    # Session I: Ambiguous first and last interactions
    # --------------------------------------------------------

    event("I", 1, "homepage", "/")

    event("I", 4, "checkout", "/checkout/cart/")

    event("I", 5, "checkout", "/checkout/")


    # --------------------------------------------------------
    # Session J: Mini cart and checkout journey
    # --------------------------------------------------------

    event(
        "J", 1, "event", None,
        "Cart", "miniCart", "Open"
    )

    event(
        "J", 2, "event", None,
        "Cart", "miniCart", "Close"
    )

    event(
        "J", 3, "checkout",
        "/checkout-cart.html?ref=home"
    )

    event(
        "J", 4, "checkout",
        "/checkout/login/"
    )

    event(
        "J", 5, "checkout",
        "/checkout/"
    )


    # --------------------------------------------------------
    # Session R: Checkout before cart page
    # --------------------------------------------------------

    event("R", 1, "checkout", "/checkout/")

    event("R", 2, "checkout", "/checkout/cart.html")


    # --------------------------------------------------------
    # Session S: Product engagement
    # --------------------------------------------------------

    actions = [

        ("selectSize", "M"),
        ("selectSize", "L"),
        ("selectSize", "m"),

        ("selectColor", "Blue"),
        ("selectColor", "blue"),

        ("imageClick", None),
        ("thumbnailClick", None),

        ("clickAccordion", "ATSAUKSMES (1)"),
        ("clickAccordion", "DETALAS")
    ]


    for i, (action, name) in enumerate(actions, 1):

        event(
            "S",
            i,
            "event",
            "/shirt",
            "ProductPage",
            action,
            name
        )


    event(
        "S",
        10,
        "event",
        None,
        "Search",
        "Click"
    )


    # ========================================================
    # 5. SAVE SYNTHETIC EVENT DATA
    # ========================================================

    db.sql("""

        SELECT * EXCLUDE(i)

        FROM clicks

    """).write_parquet(

        str(folder / "events.parquet")
    )


    # ========================================================
    # 6. GENERATE SYNTHETIC SESSION OUTCOMES
    # ========================================================

    db.sql("""

        SELECT
            token,

            MIN("time") AS session_start,

            MAX("time") AS session_end,

            CASE

                WHEN token = 'F'
                THEN 'uncertain'

                WHEN order_event IS NULL
                THEN 'no_order_observed'

                ELSE 'order_observed'

            END AS order_status,

            0 AS missing_id_signals,

            0 AS unresolved_signals,

            MAX("time") FILTER (

                WHERE i = order_event

            ) AS first_order_time

        FROM clicks

        JOIN sample USING (token)

        GROUP BY
            token,
            order_event

    """).write_parquet(

        str(folder / "sessions.parquet")
    )


# ============================================================
# 7. FEATURE ENGINEERING UNIT TESTS
# ============================================================

class TestFeatures(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        cls.rows = {}

        with TemporaryDirectory() as tmp, duckdb.connect() as db:

            folder = Path(tmp)

            # Generate synthetic datasets

            make_sample(db, folder)

            # Execute actual feature engineering pipeline

            build(folder)


            # Retrieve generated feature datasets

            for k in (3, 5, 10):

                table = db.read_parquet(

                    str(folder / f"features_{k}.parquet")
                )


                # Convert each row into a dictionary

                records = [

                    dict(zip(table.columns, row))

                    for row in table.fetchall()
                ]


                # Organise results by threshold and session

                cls.rows[k] = {

                    row["token"]: row

                    for row in records
                }


    # --------------------------------------------------------
    # Helper function for comparing expected feature values
    # --------------------------------------------------------

    def check(self, k, token, **expected):

        row = self.rows[k][token]

        for field, value in expected.items():

            with self.subTest(
                k=k,
                token=token,
                field=field
            ):

                self.assertEqual(
                    row[field],
                    value
                )


    # ========================================================
    # TEST 1: Purchase after prediction point
    # ========================================================

    def test_later_order(self):

        self.check(
            5,
            "A",
            target_purchase=1
        )

        self.assertNotIn(
            "A",
            self.rows[10]
        )


    # ========================================================
    # TEST 2: Customer never purchases
    # ========================================================

    def test_no_order(self):

        self.check(
            5,
            "B",
            target_purchase=0,
            mini_cart_opens=0,
            checkout_started=0
        )


    # ========================================================
    # TEST 3: Purchase before prediction point
    # ========================================================

    def test_early_order(self):

        self.check(
            3,
            "C",
            target_purchase=1
        )

        self.assertNotIn(
            "C",
            self.rows[5]
        )


    # ========================================================
    # TEST 4: Prevent future information leakage
    # ========================================================

    def test_no_future_information(self):

        # Before cart addition and identification

        self.check(
            5,
            "D",
            target_purchase=0,
            product_added_events=0,
            cart_additions=0,
            is_identified=0
        )


        # After cart addition and identification

        self.check(
            10,
            "D",
            target_purchase=0,
            product_added_events=1,
            cart_additions=1,
            is_identified=1
        )


        # Sessions B and D have identical first five events.
        # Their future behaviour differs.
        # All five-event predictors must remain identical.

        for feature in PREDICTORS:

            self.assertEqual(

                self.rows[5]["D"][feature],

                self.rows[5]["B"][feature],

                feature
            )


    # ========================================================
    # TEST 5: Identical timestamps at prediction boundary
    # ========================================================

    def test_tied_timestamps(self):

        self.assertNotIn(
            "E",
            self.rows[5]
        )

        self.assertIn(
            "E",
            self.rows[10]
        )


    # ========================================================
    # TEST 6: Uncertain purchase outcomes
    # ========================================================

    def test_uncertain_order(self):

        for rows in self.rows.values():

            self.assertNotIn(
                "F",
                rows
            )


    # ========================================================
    # TEST 7: Purchase exactly at prediction cutoff
    # ========================================================

    def test_order_at_cutoff(self):

        self.check(
            3,
            "Q",
            target_purchase=1
        )

        self.assertNotIn(
            "Q",
            self.rows[5]
        )


    # ========================================================
    # TEST 8: Early confirmation leakage
    # ========================================================

    def test_confirmation_at_cutoff(self):

        self.assertIn(
            "G",
            self.rows[3]
        )

        self.assertNotIn(
            "G",
            self.rows[5]
        )

        self.assertNotIn(
            "G",
            self.rows[10]
        )


    # ========================================================
    # TEST 9: Browsing and URL standardisation
    # ========================================================

    def test_browsing(self):

        self.check(
            5,
            "H",

            homepage_views=1,
            listing_views=2,
            unique_listing_pages=1,

            product_views=2,
            unique_product_pages=1,
            repeat_product_views=1,

            account_views=0,

            first_event_type="homepage",
            last_event_type="product"
        )

        self.check(
            10,
            "H",
            account_views=1
        )


    # ========================================================
    # TEST 10: Ambiguous interactions within observation window
    # ========================================================

    def test_internal_ties(self):

        self.check(
            5,
            "I",

            first_event_type="ambiguous",
            last_event_type="ambiguous",

            cart_viewed=1,
            checkout_started=1,
            cart_to_checkout=0
        )


    # ========================================================
    # TEST 11: Cart and checkout behaviour
    # ========================================================

    def test_cart_and_checkout(self):

        # First three events

        self.check(
            3,
            "J",

            mini_cart_opens=1,
            mini_cart_closes=1,

            cart_viewed=1,
            checkout_login=0,
            checkout_started=0,
            cart_to_checkout=0
        )


        # First five events

        self.check(
            5,
            "J",

            checkout_login=1,
            checkout_started=1,
            cart_to_checkout=1
        )


        # Checkout occurred before cart viewing

        self.check(
            5,
            "R",

            checkout_started=1,
            cart_viewed=1,
            cart_to_checkout=0
        )


    # ========================================================
    # TEST 12: Product engagement features
    # ========================================================

    def test_product_interactions(self):

        self.check(
            5,
            "S",

            size_selections=3,
            unique_sizes_selected=2,

            colour_selections=2,
            unique_colours_selected=1,

            image_clicks=0
        )

        self.check(
            10,
            "S",

            image_clicks=1,
            thumbnail_clicks=1,

            product_information_clicks=2,

            search_clicks=1
        )


    # ========================================================
    # TEST 13: Temporal features and chronological splits
    # ========================================================

    def test_timing_and_splits(self):

        self.check(
            5,
            "B",
            split="train",
            is_weekend=0
        )

        self.check(
            5,
            "K",

            split="validation",

            elapsed_seconds=13,
            max_event_gap_seconds=10,

            day_of_week=6,
            hour_of_day=0,
            is_weekend=1
        )

        self.check(
            5,
            "L",
            split="test"
        )


    # ========================================================
    # TEST 14: Dataset edges and split boundaries
    # ========================================================

    def test_split_boundaries_and_edges(self):

        for rows in self.rows.values():

            for token in "MNOP":

                self.assertNotIn(
                    token,
                    rows
                )


    # ========================================================
    # TEST 15: Sessions with insufficient events
    # ========================================================

    def test_short_session(self):

        self.assertIn(
            "T",
            self.rows[3]
        )

        self.assertNotIn(
            "T",
            self.rows[5]
        )

        self.assertNotIn(
            "T",
            self.rows[10]
        )


    # ========================================================
    # TEST 16: Validate ML predictor configuration
    # ========================================================

    def test_predictor_list(self):

        # Confirm number of distinct predictors

        self.assertEqual(
            len(set(PREDICTORS)),
            29
        )


        # Prevent metadata, target and audit fields
        # from entering the model

        self.assertTrue(

            set(PREDICTORS).isdisjoint({

                "token",
                "split",
                "cutoff",
                "threshold",
                "target_purchase",
                "observed_events",
                "cart_additions",
                "is_identified"

            })
        )


# ============================================================
# 8. EXECUTE TESTS
# ============================================================

if __name__ == "__main__":

    unittest.main(verbosity=2)