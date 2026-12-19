# 4F e-commerce analysis

This project uses Python and DuckDB to turn 4F event logs into session-level datasets for predicting whether a purchase will be observed later in a session.

## Setup

Run commands from the repository root with Python 3.12. Place the private export at `data/raw/4f-lv-final-export.csv`. Git ignores local data files. The notebooks in `notebooks/` are optional for exploration.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r 4f_preprocessing/requirements.txt
```

## Build the datasets

Run the stages in order. Each stage replaces its own outputs in `data/processed/`.

```sh
python 4f_preprocessing/pipeline.py
python order_stage/build_orders.py
python feature_stage/build_features.py
```

| Stage | Output | Contents |
| --- | --- | --- |
| Preprocessing | `events.parquet` | Cleaned events with parsed timestamps |
| Order attribution | `orders.parquet`, `sessions.parquet` | Candidate order IDs and session summaries by token |
| Feature extraction | `features_3.parquet`, `features_5.parquet`, `features_10.parquet` | Predictors and purchase labels after 3, 5 or 10 events |

A positive label means the first attributed order occurred strictly after the cutoff. The feature stage excludes uncertain sessions and cutoffs that split events sharing a timestamp. Keep full-session totals and order outcomes out of prediction inputs.

## Run the tests

These checks use temporary synthetic data and can run without the private export.

```sh
python 4f_preprocessing/test_pipeline.py
python order_stage/test_orders.py
python feature_stage/test_features.py
```
