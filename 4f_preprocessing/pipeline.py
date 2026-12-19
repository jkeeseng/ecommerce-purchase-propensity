"""Convert the 4F export to Parquet and summarize data quality."""
import argparse
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent
SOURCE = DATA / "userdata/4f-lv-final-export.csv"
OUTPUT = DATA / "data/processed/events.parquet"


def run(source=SOURCE, output=OUTPUT):
    source, output = Path(source).resolve(), Path(output).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if output == source or output.suffix.lower() != ".parquet":
        raise ValueError("Choose a separate .parquet output file")
    output.parent.mkdir(parents=True, exist_ok=True)
    clean = (ROOT / "sql/clean.sql").read_text()
    audit = (ROOT / "sql/audit.sql").read_text()
    with TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / "events.parquet"
        with closing(duckdb.connect()) as db:
            db.execute("SET VARIABLE source_file = ?", [str(source)])
            db.execute(clean)
            db.table("clean_events").write_parquet(str(staged), compression="zstd")
            db.read_parquet(str(staged)).create_view("events")
            result = db.execute(audit)
            report = dict(zip([col[0] for col in result.description], result.fetchone()))
        staged.replace(output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    for key, value in run(args.input, args.output).items():
        print(f"{key}: {value}")
    print(f"Saved {args.output.resolve()}")
