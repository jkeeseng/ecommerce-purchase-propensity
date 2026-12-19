# E-Commerce Purchase Propensity Modelling & Experimentation

Predicting customer purchase intent through early-session behavioural
analytics, machine learning and statistical experimentation.

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![SQL](https://img.shields.io/badge/SQL-336791)
![DuckDB](https://img.shields.io/badge/DuckDB-FFF000?logo=duckdb&logoColor=black)
![Status](https://img.shields.io/badge/Status-In%20Progress-orange)

## 1. Project Overview

This project investigates whether early customer interactions can be
used to predict purchase probability within an e-commerce shopping
session.

Using over 19.4 million behavioural events from an online sportswear
retailer, the project explores customer purchase intent, behavioural
segmentation and the effectiveness of user interface personalisation.

The objective is to develop a reproducible data science pipeline that
supports customer engagement decisions through predictive modelling
and statistical experimentation.

## 2. Business Problem

E-commerce retailers have limited opportunities to engage visitors
before they abandon a shopping session.

Identifying purchase intent early could help retailers deliver more
relevant shopping experiences, prioritise customer assistance and
evaluate personalisation strategies.

### Key Business Questions

- Can early browsing behaviour predict whether a visitor will purchase?
- Which customer behaviours are most strongly associated with conversion?
- How early can purchase intent be predicted reliably?
- How does predictive performance differ between anonymous and
  identified visitors?
- Does user interface personalisation improve purchase conversion?
- Can machine learning outperform a simple rules-based approach?

### Potential Business Applications

- Personalised product recommendations
- Targeted customer engagement
- Proactive shopping assistance
- Customer intent segmentation
- Conversion optimisation

The commercial effectiveness of any intervention would require
separate experimental validation.

## 3. Dataset

The project uses behavioural event data from the Latvian 4F
e-commerce website, associated with the research project
*One Size Does Not Fit All: Multivariant User Interface
Personalization in E-commerce*.

[Original dataset](https://drive.google.com/drive/folders/1u3gX6iC8QvEaQwcY583-qBmHvveSOGq1)

### Dataset Summary

| Metric | Value |
|---|---:|
| Observation period | April–November 2023 |
| Total behavioural events | 19,457,888 |
| Shopping sessions | 1,054,877 |
| Unique fingerprints | 918,239 |
| Unique user IDs | 259,970 |
| Product page views | 6,345,244 |
| Add-to-cart events | 96,065 |
| Recorded purchase events | 5,674 |
| Distinct valid order IDs | 4,556 |
| Sessions with attributed orders | 4,511 |

### Customer Interactions

The dataset captures multiple stages of the customer journey,
including:

- Homepage visits
- Product listing views
- Product page views
- Product image interactions
- Size and colour selection
- Search interactions
- Add-to-cart activity
- Checkout activity
- Order placement

Raw customer data and generated Parquet datasets are excluded
from this repository.

## 4. Project Architecture

```mermaid
flowchart TD
    A[Raw Customer Events] --> B[Data Preprocessing]
    B --> C[Cleaned Events]
    C --> D[Order Attribution]
    D --> E[Session Outcomes]
    C --> F[Feature Engineering]
    E --> F
    F --> G[Exploratory Data Analysis]
    G --> H[Rules-Based Baseline]
    G --> I[Machine Learning Models]
    H --> J[Model Evaluation]
    I --> J
    C --> K[Historical Experiment Analysis]
    E --> K
    J --> L[Business Recommendations]
    K --> L
```

Python manages pipeline execution, automated validation and data
exports. DuckDB SQL handles event transformations, aggregations
and behavioural feature engineering.

## 5. Data Preprocessing

The preprocessing pipeline transforms raw CSV records into
structured Parquet datasets suitable for analytical workloads.

### Data Quality Checks

- Missing and invalid timestamps
- Missing event types
- Null and placeholder values
- Customer identifier completeness
- Event count reconciliation
- Session identifier consistency

### Customer Identity Assessment

Initial exploration identified substantial differences in customer
identifier availability.

| Metric | Count |
|---|---:|
| Events with missing user IDs | 4,333,808 |
| Potentially recoverable through fingerprints | 288,471 |
| Ambiguous fingerprint mappings | 14,737 |
| No known user mapping | 4,030,600 |

Some fingerprints were associated with multiple user IDs, while
individual user IDs could also appear across multiple fingerprints.

The project therefore uses the validated session token as its
primary modelling unit and retains anonymous shopping sessions.

Raw customer identifiers are excluded from the predictive features.

## 6. Purchase Attribution

Recorded purchase events do not necessarily represent unique
customer orders.

The dataset contains repeated purchase signals, missing order
identifiers and orders appearing across multiple shopping sessions.

### Purchase Reconciliation

| Metric | Count |
|---|---:|
| Raw purchase signals | 5,674 |
| Purchase signals with missing order IDs | 211 |
| Distinct valid order IDs | 4,556 |
| Order IDs appearing across multiple sessions | 19 |
| Successfully attributed orders | 4,556 |
| Unresolved valid order IDs | 0 |

Valid order IDs are deduplicated and attributed to their earliest
observed session when attribution is unambiguous.

### Session Classification

| Session outcome | Sessions |
|---|---:|
| No order observed | 1,050,142 |
| Order observed | 4,511 |
| Uncertain | 224 |
| **Total** | **1,054,877** |

Uncertain purchase outcomes are excluded from supervised modelling
to reduce label noise.

The purchase outcome represents observed order placement.
Payment completion, cancellations and returns are not established
by this label.

## 7. Predictive Modelling Framework

### Problem Definition

Predict the probability that a visitor who has not yet purchased
will place an order during the remainder of their current shopping
session.

This is formulated as a binary classification problem.

| Target | Definition |
|---|---|
| 1 | An attributed order occurs after the prediction point |
| 0 | No order is observed during the remaining session |

### Prediction Thresholds

Three observation windows are investigated to evaluate the
trade-off between early intervention and predictive performance.

| Observation window | Objective |
|---|---|
| First 3 events | Maximise early-session coverage |
| First 5 events | Balance behavioural information and coverage |
| First 10 events | Evaluate the value of additional behaviour |

Initial exploration identified the following session coverage
before modelling exclusions.

| Threshold | Sessions reaching threshold |
|---|---:|
| 3 events | 959,941 |
| 5 events | 567,888 |
| 10 events | 390,899 |

Later prediction points provide additional behavioural information
but reduce the population of visitors eligible for scoring.

Model comparisons will account for differences in session coverage
and population composition.

## 8. Feature Engineering

Thirteen candidate predictors are generated using customer
interactions available at each prediction threshold.

| Feature | Description |
|---|---|
| `product_views` | Number of product page views |
| `listing_views` | Number of product listing views |
| `unique_product_pages` | Distinct cleaned product page URLs |
| `thumbnail_clicks` | Product thumbnail interactions |
| `size_selections` | Product size selection events |
| `colour_selections` | Product colour selection events |
| `cart_additions` | Add-to-cart events |
| `checkout_started` | Whether a checkout page was visited |
| `search_clicks` | Search interaction count |
| `elapsed_seconds` | Time taken to reach the prediction point |
| `is_identified` | User ID availability by the prediction point |
| `hour_of_day` | Hour of the prediction point |
| `day_of_week` | Day of the prediction point |

The generated datasets contain one row per eligible shopping
session for each prediction threshold.

### Example Observation Window

| Event | Customer activity | Available at event 5 |
|---|---|---|
| 1 | Homepage visit | Yes |
| 2 | Browse products | Yes |
| 3 | View product | Yes |
| 4 | Select colour | Yes |
| 5 | Select size | Yes |
| 6 | View another product | No |
| 7 | Add to cart | No |
| 8 | Purchase | No |

At event five, this session has zero cart additions and a
positive purchase target.

This reproduces the information that would be available when
making an early-session prediction.

## 9. Data Leakage Prevention

The feature engineering pipeline separates the behavioural
observation window from the subsequent purchase outcome.

The following controls are implemented:

- Restrict behavioural features to events occurring at or before
  the prediction cutoff.
- Exclude sessions that have already purchased by the cutoff.
- Exclude uncertain purchase outcomes.
- Exclude ambiguous timestamp ties spanning prediction boundaries.
- Calculate identification status using information available
  within the observation window.
- Validate that the observed event count matches the intended
  prediction threshold.
- Exclude potentially incomplete sessions at dataset boundaries.
- Exclude sessions crossing chronological dataset partitions.

### Temporal Data Splitting

The modelling framework uses chronological partitions to simulate
prediction on future shopping sessions.

| Partition | Period | Purpose |
|---|---|---|
| Training | April–September 2023 | Feature analysis and model training |
| Validation | October 2023 | Model selection and hyperparameter tuning |
| Testing | November 2023 | Final performance evaluation |

The first and last dataset days are excluded to reduce the risk
of incomplete session observations.

Repeat visitors may appear across chronological partitions.

## 10. Automated Testing

Automated tests use synthetic shopping sessions with predefined
outcomes to validate the feature engineering pipeline.

| Test scenario | Status |
|---|---|
| Purchase before prediction cutoff | Passed |
| Purchase after prediction cutoff | Passed |
| Future behavioural information leakage | Passed |
| Non-purchasing sessions | Passed |
| Ambiguous timestamp boundaries | Passed |
| Uncertain purchase outcomes | Passed |

Additional pipeline checks validate row counts, observation
windows and duplicate session-threshold combinations.

## 11. Planned Machine Learning Approach

The project will compare three predictive approaches.

| Approach | Purpose |
|---|---|
| Rules-based baseline | Establish an interpretable business benchmark |
| Logistic regression | Evaluate an interpretable statistical model |
| LightGBM | Capture nonlinear behavioural relationships and interactions |

Each approach will be evaluated across the three prediction
thresholds.

### Evaluation Metrics

Purchase events represent a small proportion of shopping sessions,
making class imbalance an important modelling consideration.

Planned evaluation metrics include:

- Precision-recall AUC
- ROC-AUC
- Precision and recall
- Lift at selected customer targeting percentages
- Probability calibration
- Brier score
- Eligible session coverage

Model evaluation will also examine performance across anonymous
and identified visitor segments.

## 12. Planned Experimentation and Statistical Analysis

The dataset contains historical user interface variants that
provide an opportunity to investigate customer conversion outcomes.

Planned analysis includes:

- Experiment assignment and exposure validation
- Cross-variant contamination assessment
- Sample ratio mismatch checks
- Conversion rate comparisons
- Absolute and relative treatment effects
- Confidence intervals
- Statistical significance testing
- Statistical power and minimum detectable effect
- Multiple comparison adjustments

Causal interpretation will depend on whether the historical
experiment design and assignment mechanism can be validated.

Predictive associations will be distinguished from the causal
effects of customer-facing interventions.

## 13. Technology Stack

| Technology | Application | Status |
|---|---|---|
| Python | Pipeline orchestration and validation | Implemented |
| DuckDB | Event processing and analytical queries | Implemented |
| SQL | Data transformation and feature engineering | Implemented |
| Parquet | Columnar data storage | Implemented |
| unittest | Automated testing | Implemented |
| pandas | Exploratory data analysis | In progress |
| Matplotlib / Seaborn | Data visualisation | Planned |
| scikit-learn | Predictive modelling and evaluation | Planned |
| LightGBM | Gradient boosting | Planned |
| SciPy | Statistical hypothesis testing | Planned |
| SHAP | Model explainability | Planned |
| MLflow | Experiment tracking | Planned |
| FastAPI | Model serving | Planned |

## 14. Repository Structure

```text
.
├── preprocessing/
│   ├── sql/
│   │   ├── clean.sql
│   │   └── audit.sql
│   ├── pipeline.py
│   └── test_pipeline.py
│
├── order_stage/
│   ├── sql/
│   │   ├── orders.sql
│   │   └── sessions.sql
│   ├── build_orders.py
│   └── test_orders.py
│
├── feature_stage/
│   ├── sql/
│   │   └── features.sql
│   ├── build_features.py
│   └── test_features.py
│
├── notebooks/
│   └── 01_feature_eda.ipynb
├── data/                  # Local raw, staging and processed files
├── .venv/                 # Local Python environment
├── requirements.txt
├── .gitignore
└── README.md
```

## 15. Getting Started

### Environment Setup

Create a Python virtual environment from the repository root.

```bash
python3 -m venv .venv

source .venv/bin/activate

python3 -m pip install -r requirements.txt
```

### Run Automated Tests

```bash
python3 preprocessing/test_pipeline.py

python3 order_stage/test_orders.py

python3 feature_stage/test_features.py
```

### Execute the Data Pipeline

Place the original export at `data/raw/4f-lv-final-export.csv`. The scripts resolve their default paths relative to the repository.

Run the pipelines in sequence.

```bash
python3 preprocessing/pipeline.py

python3 order_stage/build_orders.py

python3 feature_stage/build_features.py
```

### Preprocessing details

To use custom paths, run `python3 preprocessing/pipeline.py --input /path/to/export.csv --output /path/to/events.parquet`. Relative arguments use the current working directory. Downstream stages expect `data/processed/events.parquet`.

- `preprocessing/sql/clean.sql` reads a semicolon-delimited Windows-1252 CSV with a header. Empty fields and literal NULL values become SQL nulls. All columns remain text except time, which becomes a timestamp. Invalid timestamps become null. The query trims type and converts blank types to null.
- The pipeline keeps all rows, including duplicates and events without user IDs. It writes a temporary Zstandard-compressed Parquet file beside the destination.
- `preprocessing/sql/audit.sql` reports row count, date range, missing or invalid times, missing types and missing user IDs. These counts are informational. A successful audit replaces the destination even when missing values are present. Query failures leave the previous output intact.

Keep the original CSV for reviewing invalid values. The tests use temporary synthetic data.

### Generated Datasets

The processed datasets are stored locally and excluded from
version control.

```text
data/processed/
├── events.parquet
├── orders.parquet
├── sessions.parquet
├── features_3.parquet
├── features_5.parquet
└── features_10.parquet
```

## 16. Project Roadmap

### Phase 1 — Data Engineering

- [x] Raw data exploration
- [x] Data quality assessment
- [x] Modular preprocessing pipeline
- [x] Customer identity assessment
- [x] Session validation
- [x] Order deduplication and attribution

### Phase 2 — Feature Engineering

- [x] Prediction threshold definition
- [x] Purchase target construction
- [x] Behavioural feature generation
- [x] Temporal dataset partitioning
- [x] Data leakage prevention
- [x] Synthetic test scenarios
- [ ] Feature distribution analysis
- [ ] Feature selection

### Phase 3 — Predictive Modelling

- [ ] Rules-based baseline
- [ ] Logistic regression
- [ ] LightGBM
- [ ] Hyperparameter optimisation
- [ ] Model calibration
- [ ] Model explainability
- [ ] Commercial evaluation

### Phase 4 — Experimentation

- [ ] Historical experiment validation
- [ ] Statistical hypothesis testing
- [ ] Treatment effect estimation
- [ ] Statistical power analysis
- [ ] Business recommendations

### Phase 5 — Deployment and Monitoring

- [ ] Experiment tracking
- [ ] Model serving API
- [ ] Model performance monitoring
- [ ] Data drift monitoring

## Author

Joanne Keeseng

[GitHub](https://github.com/jkeeseng)