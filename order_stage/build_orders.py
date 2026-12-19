from pathlib import Path
import argparse
import duckdb

HERE = Path(__file__).resolve().parent

def build(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    with duckdb.connect() as db:
        db.execute("SET threads=2")
        db.read_parquet(str(path)).create_view("events")
        for name in ["orders", "sessions"]:
            db.execute((HERE/"sql"/(name+".sql")).read_text())
        counts = db.execute("""
            SELECT (SELECT count(*) FROM signals),
                   (SELECT count(*) FROM orders),
                   (SELECT count(*) FROM orders WHERE session_count>1),
                   (SELECT count(*) FROM orders WHERE order_token IS NULL),
                   count(*), sum(order_count), sum(event_count),
                   count(*) FILTER (WHERE token IS NULL OR session_start IS NULL),
                   (SELECT count(*) FROM events)
            FROM sessions
        """).fetchone()
        signals, orders, shared, unresolved, sessions, credited, total, bad, raw = counts
        if bad or not sessions or credited + unresolved != orders or total != raw:
            raise ValueError(f"Reconciliation failed: {counts}")
        print(f"{signals} purchase signals, {orders} distinct order IDs, {shared} cross-session IDs")
        print(f"{unresolved} unresolved IDs, {credited} attributed orders, {sessions} sessions")
        for status, n in db.execute("SELECT order_status,count(*) FROM sessions GROUP BY 1 ORDER BY 1").fetchall():
            print(status, n)
        for name in ["orders","sessions"]:
            out = path.with_name(name+".parquet")
            tmp = out.with_suffix(".building.parquet")
            db.table(name).write_parquet(str(tmp), compression="zstd")
            tmp.replace(out)
            print(out)

if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--input", type=Path)
    source = cli.parse_args().input
    if source is None:
        options = [p/"data/processed/events.parquet" for p in (HERE, *HERE.parents)]
        source = next((p for p in options if p.is_file()), None)
        if source is None:
            cli.error("Use --input /path/to/events.parquet")
    build(source)
