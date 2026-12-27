# Zippto Night Owl: are late-night orders making or losing money?

**Answer:** on the 8 weeks since launch, night orders lose **INR 21.5 per order (-INR 632k in total)** while day orders make **+INR 97.2**. Free delivery lifts night orders by **+14.9%** but the lift fades to about 0 by week 16 and costs margin. Recommendation: restore the INR 25 fee, keep nights in Bengaluru and Mumbai, pause Gurugram and Hyderabad.

## Deliverables

| Requirement | Where |
|---|---|
| M1 Data quality log | [report section 1](docs/report.md), [outputs/dq_log.csv](outputs/dq_log.csv), [sql/01_clean.sql](sql/01_clean.sql) |
| M2 Unit economics | [report section 2](docs/report.md), [sql/03_unit_economics.sql](sql/03_unit_economics.sql) |
| M3 12 questions + queries | [docs/answer_table.md](docs/answer_table.md), [sql/02_answers.sql](sql/02_answers.sql) |
| M4 Experiment readout | [report section 4](docs/report.md), [src/experiment.py](src/experiment.py) |
| M5 Dashboard | [dashboard/app.py](dashboard/app.py) (Streamlit) |
| M6 CFO memo (1 page) | [docs/cfo_memo.pdf](docs/cfo_memo.pdf) |
| M7 AI judgment | [report section 8](docs/report.md) |
| Bonus: halo, forecast, ask-the-data | [src/bonus.py](src/bonus.py), report section 6, dashboard tabs "Forecast" and "Ask the data" |

Full report: [docs/report.pdf](docs/report.pdf).

## The 12 answers

| # | Answer |
|---|---|
| 1 | 316,981 delivered orders |
| 2 | Bengaluru 32,123,771.74 > Mumbai 29,164,027.49 > Gurugram 17,017,372.66 > Hyderabad 16,815,852.52 |
| 3 | 16.89% night |
| 4 | AOV night 475.08 / day 575.30 |
| 5 | On-time night 80.31% / day 66.58% |
| 6 | Margin per order night -21.52 / day +97.17 |
| 7 | Hyderabad (-52.14 per night order) |
| 8 | Night repeat rate 85.72% |
| 9 | Refund rate night 2.72% / day 1.81% |
| 10 | 3,702 duplicate rows removed |
| 11 | 102,224 raw rows in UTC |
| 12 | Free 0.7467 vs control 0.6501 night orders per user, +14.85% |

## Run it

```
pip install -r requirements.txt
# put the dataset CSVs in raw/ (unzipped from the brief)
python src/run_pipeline.py     # SQL (DuckDB) -> outputs/
python src/experiment.py       # experiment readout
python src/bonus.py            # halo, scenarios, forecast
python src/charts.py           # figures in docs/img
python src/validate.py         # independent pandas re-computation of all 12 answers
python src/build_docs.py       # answer table + PDFs (needs Microsoft Edge)
streamlit run dashboard/app.py
```

The dashboard reads `outputs/orders_clean.parquet` and the CSV/JSON results, which are committed so it runs without the raw data.

## Method notes

- Timestamps from the legacy POS (trailing `Z`) are UTC and were converted to IST before bucketing, since this moves about 17.7k orders across the night/day boundary.
- Duplicates are matched on `order_id` after the timezone fix (exact-row matching finds only 1,133 of 3,702).
- Refund rows are attributed to the original order's time. Store cost (INR 2.06M) includes store-nights with no orders.
- Experiment is intent-to-treat on all 42,000 assigned users.
