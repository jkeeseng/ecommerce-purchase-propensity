"""Test selective deduplication and downstream pipelines."""

from pathlib import Path
from tempfile import TemporaryDirectory

import unittest
import duckdb

from deduplication_stage.build_deduplicated_events import build
from order_stage.build_orders import build as build_orders
from feature_stage.build_features import build as build_features


class TestDeduplication(unittest.TestCase):

    def test_pipeline(self):

        with TemporaryDirectory() as tmp, duckdb.connect() as db:

            folder = Path(tmp)

            source = folder / "events.parquet"

            # Create synthetic customer interactions
            # Each original event is repeated twice

            db.sql("""
                SELECT

                    'A' AS token,

                    TIMESTAMP '2023-05-01'
                        + i * INTERVAL '1 second' AS "time",

                    CASE

                        WHEN i = 8
                        THEN 'product-added'

                        WHEN i = 11
                        THEN 'event'

                        ELSE 'product'

                    END AS type,

                    '/shirt' AS url,

                    'user1' AS userId,

                    CASE

                        WHEN i = 6
                        THEN 'ProductPage'

                        WHEN i = 11
                        THEN 'Purchase'

                    END AS category,

                    CASE

                        WHEN i = 6
                        THEN 'selectSize'

                        WHEN i = 11
                        THEN 'Order'

                    END AS action,

                    CASE
                        WHEN i = 11
                        THEN 'order1'
                    END AS name

                FROM range(1, 12) AS t(i)

                CROSS JOIN range(2)

            """).write_parquet(str(source))

            # Run deduplication

            path = build(folder)

            # Verify original dataset remains unchanged

            self.assertEqual(
                db.read_parquet(str(source))
                .count("*")
                .fetchall()[0][0],
                22
            )

            # Verify deduplicated dataset

            self.assertEqual(
                db.read_parquet(str(path))
                .count("*")
                .fetchall()[0][0],
                14
            )

            # Execute existing downstream pipelines

            build_orders(path)

            build_features(path.parent)

            # Validate five-event features

            five = db.read_parquet(
                str(path.parent / "features_5.parquet")
            )

            self.assertEqual(
                five.project(
                    "product_views, cart_additions, target_purchase"
                ).fetchall(),
                [(5, 0, 1)]
            )


if __name__ == "__main__":

    unittest.main()