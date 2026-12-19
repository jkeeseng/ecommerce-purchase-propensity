"""Build purchase prediction datasets at three event cutoffs."""
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

HERE = Path(__file__).resolve().parent
PROCESSED = HERE.parent / "data" / "processed"
CUTOFFS = (3, 5, 10)


def build(folder=PROCESSED):
    folder = Path(folder).resolve()
    outputs = {k: folder / f"features_{k}.parquet" for k in CUTOFFS}
    query = (HERE / "sql" / "features.sql").read_text()
    with TemporaryDirectory(dir=folder) as tmp:
        with duckdb.connect() as db:
            for name in ("events", "sessions"):
                source = folder / f"{name}.parquet"
                if not source.is_file():
                    raise FileNotFoundError(source)
                db.read_parquet(str(source)).create_view(name)
            db.execute("CREATE TEMP TABLE features AS " + query)
            for k, output in outputs.items():
                rows = db.table("features").filter(f"event_number = {k}")
                rows.write_parquet(str(Path(tmp) / output.name), compression="zstd")
        for output in outputs.values():
            (Path(tmp) / output.name).replace(output)
    return outputs


if __name__ == "__main__":
    for path in build().values():
        print(path)
