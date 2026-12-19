# 4F preprocessing

Run these commands from `4f_preprocessing/` with Python 3.10 or newer.

```sh
python3 -m pip install -r requirements.txt
python3 -m unittest -v
python3 pipeline.py
```

The default input is `../userdata/4f-lv-final-export.csv`.
The default output is `../data/processed/events.parquet`.
Both paths are relative to the script. To use other files, pass paths relative to your working directory or absolute paths.

```sh
python3 pipeline.py --input /path/to/export.csv --output /path/to/events.parquet
```

## Data handling

- `sql/clean.sql` reads a semicolon-delimited Windows-1252 CSV with a header. Empty fields and literal NULL values become SQL nulls. All columns remain text except time, which becomes a timestamp. Invalid timestamps become null. The query trims type and converts blank types to null.
- The pipeline keeps all rows, including duplicates and events without user IDs. It writes a temporary Zstandard-compressed Parquet file beside the destination.
- `sql/audit.sql` reports row count, date range, missing or invalid times, missing types and missing user IDs. These counts are informational. A successful audit replaces the destination even when missing values are present. Query failures leave the previous output intact.

Keep the original CSV for reviewing invalid values. The tests use temporary synthetic data.
