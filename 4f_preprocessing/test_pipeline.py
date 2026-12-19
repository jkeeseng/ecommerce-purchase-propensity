import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from pipeline import run


class PipelineTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "4f's sample.csv"
        self.output = Path(folder.name) / "processed/events.parquet"
        self.source.write_bytes(
            ('userId;type;time;name\n'
             '001; event ;2023-04-01 10:00:00;"café; test"\n'
             'NULL;   ;unknown;other\n').encode("cp1252")
        )

    def test_clean_and_audit(self):
        report = run(self.source, self.output)
        self.assertEqual(report["total_events"], 2)
        for key in ("missing_type", "missing_user_id", "missing_or_invalid_time"):
            self.assertEqual(report[key], 1)
        rows = duckdb.execute(
            'SELECT "userId", "type", name FROM read_parquet(?) ORDER BY name',
            [str(self.output)],
        ).fetchall()
        self.assertEqual(rows, [("001", "event", "café; test"), (None, None, "other")])

    def test_failed_audit_keeps_previous_output(self):
        run(self.source, self.output)
        previous = self.output.read_bytes()
        self.source.write_text("type;time\nevent;invalid\n")
        with self.assertRaises(duckdb.Error):
            run(self.source, self.output)
        self.assertEqual(self.output.read_bytes(), previous)

    def test_protect_source(self):
        with self.assertRaises(ValueError):
            run(self.source, self.source)


if __name__ == "__main__":
    unittest.main()
