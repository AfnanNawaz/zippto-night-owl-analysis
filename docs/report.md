# Zippto Night Owl: are late-night orders making or losing money?

**Short answer: losing money, about INR 0.63M in the 8 weeks since launch (INR -21.5 per night order against +97.2 for a day order). The free-delivery waiver made it worse and its order lift is fading. Nights only come close to paying for themselves in Bengaluru and Mumbai, and only with the INR 25 fee restored.**

All numbers are reproducible: `python src/run_pipeline.py && python src/experiment.py && python src/bonus.py`. Cleaned orders, 12 answers with their SQL: [answer_table.md](answer_table.md). Dashboard: `streamlit run dashboard/app.py`.

## 1. Data quality (M1)

Raw `orders.csv`: **340,249 rows** (321,328 `DELIVERED`, 10,128 `REFUNDED` rows, 8,793 `CANCELLED`). Final cleaned delivered orders: **316,981**.

| # | Issue found | Rows affected | Fix | Before -> after |
|---|---|---|---|---|
| 1 | **UTC and IST mixed.** `legacy_pos` rows carry a trailing `Z` (UTC); `app` rows are IST. The `Z` <=> `legacy_pos` rule holds on 100% of rows | **102,224** | Add 5h30m to every UTC row before any hour or day bucketing | 17,710 of these rows flip between night and day if left unconverted (night orders since launch would read 23,876 instead of 29,343, -19%). Rider cost is also priced by hour, so it would be wrong too |
| 2 | **City spellings**: 13 variants (`bengaluru `, Bangalore, BLR, Bombay, Gurgaon, Hyd, case and trailing-space variants) | 102,359 | `lower(trim())` mapped to 4 cities; checked against the store's own city (0 mismatches) | 13 -> 4 cities |
| 3 | **Duplicate orders**: the same `order_id` twice. 2,155 are the same order in one system, 1,547 are logged by both systems (app IST + POS UTC, differing in city spelling and timestamp format). Only 1,133 are exact full-row copies, so `SELECT DISTINCT` is not enough | **3,702** | Dedupe on `order_id` after the UTC fix (both copies then show the same instant); keep the app copy | 340,249 -> 336,547 |
| 4 | **Test orders** (`T...` ids, `C_TEST_QA`, `is_test = True`, GMV INR 1) | 917 | Removed (17 of them were also duplicated) | 336,547 -> 335,647 non-test |
| 5 | **Refunds as negative rows**: `<order_id>-R`, status `REFUNDED`, negative GMV, stamped exactly 6h after the order. 123 refund rows were duplicated | 10,128 (10,005 after dedupe) | Separated from orders, summed per original `order_id` and attached to it. Refund time is never used for bucketing: 4,303 refund rows would land in a different night/day class than their order | 10,005 refunds linked to 10,005 delivered orders (100% match) |
| 6 | **Cancelled orders** | 8,661 | Excluded (delivered only) | |
| | **Result** | | | **316,981 delivered orders** (335,647 - 10,005 refund rows - 8,661 cancelled) |

Other checks that found nothing: no null cities, stores or timestamps; no negative GMV on non-refund rows; every customer is in `customers.csv` and `experiment_assignment.csv`; night orders only come from the 16 night-enabled stores and only after launch; no orders between 04:00 and 06:00.

## 2. Unit economics (M2)

Cost sheet build-up per order: **net revenue = 22% x (GMV - discount) + delivery fee**, minus **rider cost by the hour the order was placed** (INR 58 at 00-04, 34 by day, 42 at 22-24), minus **INR 7 packaging**, minus **night store cost** (INR 2,300 x 16 night-enabled stores x 56 nights since launch = **INR 2,060,800**, charged whether or not a store-night had orders and spread over the store's own night orders).

![Margin waterfall](img/waterfall.png)

| Since launch | Orders | Net revenue | Rider | Packaging | Store | **Margin / order** | Total margin |
|---|---|---|---|---|---|---|---|
| Day | 144,383 | 138.99 | 34.81 | 7.00 | 0.00 | **+97.17** | +INR 14.03M |
| Night | 29,343 | 113.71 | 58.00 | 7.00 | 70.23 | **-21.52** | -INR 0.63M |

**Are night orders margin-positive? Before fixed store cost, yes (+INR 48.7 per order). After it, no (-21.5).** Night AOV is lower (475 vs 575), rider cost is about INR 23 higher, and the fixed store cost is the swing factor: break-even needs about 42,300 night orders at today's mix (+44%), or about 2,080 orders per store at the standard INR 25 fee.

| Night, by city | Orders | Orders per store | Margin / night order | Total after store cost |
|---|---|---|---|---|
| Bengaluru | 10,070 | 2,518 | -1.77 | -INR 17.8k |
| Mumbai | 8,973 | 2,243 | -9.41 | -INR 84.4k |
| Gurugram | 5,239 | 1,310 | -50.65 | -INR 265.4k |
| Hyderabad | 5,061 | 1,265 | **-52.14** | -INR 263.9k |

Hour bands: margin is flat across the night (-21.5 at 00-02, -21.6 at 02-04) and flat across the day (+94 to +99); see `outputs/ue_by_band.csv`. The hour does not matter, the store cost does.

![Margin by hour](img/margin_by_hour.png)

**Sensitivity to refunds** (the cost sheet does not deduct them): night refund rate is 2.72% of GMV vs 1.81% by day. If refunded GMV is treated as a full cost, night margin falls to -34.4 and day to +86.8. If only the 22% goods margin is lost, night is -24.4 and day +94.9. The conclusion does not change.

## 3. The 12 questions (M3)

Full table with queries: [answer_table.md](answer_table.md). Headline answers:

| # | Answer |
|---|---|
| 1 | 316,981 delivered orders |
| 2 | Bengaluru 32,123,771.74 > Mumbai 29,164,027.49 > Gurugram 17,017,372.66 > Hyderabad 16,815,852.52 |
| 3 | 16.89% night (29,343 of 173,726) |
| 4 | Night INR 475.08, day INR 575.30 |
| 5 | On-time: night 80.31%, day 66.58% |
| 6 | Margin per order: night -21.52, day +97.17 |
| 7 | Hyderabad (-52.14 per night order) |
| 8 | Night repeat rate 85.72% (7,687 of 8,968) |
| 9 | Refund rate: night 2.72%, day 1.81% |
| 10 | 3,702 duplicate rows removed |
| 11 | 102,224 raw rows in UTC |
| 12 | Free delivery 0.7467 vs control 0.6501 night orders per assigned user, lift +14.85% |

## 4. Experiment readout (M4)

**Design.** 42,000 customers assigned on 28 Sep (21,098 free delivery, 20,902 control). Treatment is confirmed in the data: every night order in the free group has a INR 0 delivery fee, every night order in control has INR 25. Analysis is intent-to-treat: every assigned user is in the denominator, including users with zero night orders. Primary metric: night orders per assigned user. Tests are at user level (no pseudo-replication); CIs for lifts are bootstrap (4,000 resamples).

**Randomisation checks.** Group split 50.2/49.8 (sample-ratio chi-square p = 0.34). City mix balanced (p = 0.49). Pre-launch orders per user 3.408 vs 3.414 (p = 0.83), pre-launch GMV p = 0.53. One flag: free-group users have 3 fewer days of tenure (254 vs 257, p = 0.009, standardised difference 0.03). That is tiny, tenure has no relationship with night orders (r = 0.008), and adjusting for tenure, city and pre-launch orders moves the effect from 0.0966 to 0.0968. Randomisation looks sound.

| Metric (since launch) | Free delivery | Control | Difference (95% CI) | p |
|---|---|---|---|---|
| **Night orders per assigned user** | 0.7467 | 0.6501 | +0.097 (+0.067, +0.126), **+14.9% (+10.0%, +19.8%)** | <0.001 |
| Conversion (>= 1 night order) | 21.53% | 21.18% | +0.35 pp (-0.43, +1.14) | 0.38 |
| Orders per night customer (descriptive) | 3.47 | 3.07 | +0.40 (+0.33, +0.47) | <0.001 |
| Night AOV (INR) | 475.54 | 474.54 | +0.99 (-4.19, +6.18) | 0.71 |
| Night margin per order, before store cost (INR) | 37.26 | 61.99 | -24.73 | <0.001 |
| **Night margin per assigned user, before store cost (INR)** | 27.82 | 40.30 | **-12.48 (-14.16, -10.80)** | <0.001 |
| Day orders per assigned user | 3.454 | 3.421 | +0.033 (-0.026, +0.091) | 0.28 |
| Total margin per user (night + day), before store cost | 364.37 | 371.84 | -7.47 (-13.77, -1.16) | 0.02 |

Reading it: free delivery does not bring more people to night (conversion is flat); it makes existing night buyers order more often. Basket size does not change. It does not pull orders out of the day (day orders +0.03, not significant) and it does not add any. Every extra order is worth INR 37, but the waiver gives up INR 25 on all of them, so it would need about **+66% more orders** to pay for itself. It delivered +15%.

**Novelty effect: yes, strongly.**

![Novelty](img/novelty.png)

Weekly lift: +36.6% (week 9), +27.2%, +12.0%, +14.4%, +10.2%, +12.5%, +7.5%, **0.0% (week 16, CI -7.5% to +8.5%)**. Slope -4.3 points per week (p = 0.002); user-level treatment x week interaction p < 0.001. First four weeks +22.4%, last four weeks +7.5%. The 14.85% answer to Q12 is an average over a decaying curve. A steady-state lift of 0-8% is the more honest planning number. Even in the early weeks, margin per user was INR 5.2 lower with free delivery; in the late weeks, INR 7.3 lower.

By city (night orders per user lift): Bengaluru +10.7% (3.2, 19.1), Gurugram +21.9% (10.4, 35.1), Hyderabad +10.5% (-0.1, 22.2), Mumbai +18.1% (9.9, 27.6). All positive; differences between cities are within the noise of the intervals.

**Could the result be wrong?** What I checked and what remains:
- *Broken randomisation / SRM*: checked, passes.
- *Novelty and short horizon*: confirmed, it is the main caveat. Eight weeks cannot tell us whether the lift settles at zero or at a small positive level. The week-16 CI (-7.5% to +8.5%) is consistent with both.
- *Power*: minimum detectable effect at 80% power is +6.5% of control over the whole period, so we can see the average effect but weekly late-period effects are underpowered.
- *CUPED*: pre-launch orders barely predict night orders (variance reduction 0.007%), so no precision was gained.
- *Metric choice and multiplicity*: night orders per user was the primary metric; the rest are secondary and reported with intervals, not hunted for significance.
- *Cost-sheet dependence*: the margin conclusion depends on INR 25 fee, 22% take and INR 58 rider cost. The order-lift conclusion does not.
- *Not tested*: spillovers (shared riders and stores between arms), longer-term retention after the waiver ends, and whether users who never saw the night option behave differently.

## 5. Decision scenarios (8 weeks, whole base)

Volumes are the control arm's per-user rates, margins are the control arm's per-order margins (INR 25 fee, no novelty lift).

![Scenarios](img/scenarios.png)

| Policy | Night contribution after store cost |
|---|---|
| Status quo (free for half, INR 25 for half) | **-INR 632k** |
| Free delivery for everyone | -INR 892k |
| Restore INR 25 fee, all 4 cities | -INR 368k |
| **Restore INR 25 fee, Bengaluru + Mumbai only** | **+INR 69k** (Bengaluru +75k, Mumbai -6k) |

Gurugram and Hyderabad earn about INR 593k before store cost against INR 1.03M of store cost, so pausing them is worth about INR 437k per 8 weeks. They run 1,265 to 1,310 orders per store against about 2,080 needed.

## 6. Bonus analyses

**Do night users order more during the day? No.** Customers who placed a night order have the same number of day orders as everyone else: 3.45 vs 3.40 before launch, 3.44 vs 3.44 after (ratio 1.016 -> 1.001). Difference-in-differences: -0.05 day orders per user over 8 weeks (CI -0.11, +0.01, p = 0.09). The experiment points the same way: free delivery lifted night orders but not day orders. The 85.7% night repeat rate (Q8) is a statement about who chooses nights (already heavy users, observed over 56 nights), not evidence of a habit that spills into the day.

**4-week night demand forecast** (status quo policy): about **13,900 night orders over 23 Nov - 20 Dec** (80% interval 13,500 - 14,300), roughly 3,500 per week with a slow drift down. Model: negative-binomial GLM on daily orders with log-time trend and day-of-week, simulated for parameter uncertainty. Back-test (train to 8 Nov, predict 14 days): 3.3% daily error and 1.0% error on the 14-day total, against 3.9% and 2.4% for a repeat-last-week baseline. The forecast assumes today's pricing; it is not valid if the fee changes. Per-city weekly forecasts in `outputs/forecast_weekly.csv`.

![Forecast](img/forecast.png)

**Ask the data**: a rule-based question router in the dashboard (no LLM, no network). It maps a question to a vetted SQL query on the cleaned orders and shows the SQL it ran.

## 7. Dashboard (M5)

`streamlit run dashboard/app.py`. KPIs: orders, GMV, AOV, margin per order, repeat rate, on-time %, refund rate. Filters: period, night/day, city, hour band, week range, experiment group. Tabs: trends, unit economics (waterfall), drill-down (city -> store -> hour -> day), experiment readout with the novelty chart, forecast, ask-the-data. KPI values at the default filters match the answer table (e.g. night since launch: 29,343 orders, AOV 475, margin -21.5, repeat 85.7%, on-time 80.3%).

## 8. AI judgment (M7)

**Where AI helped.** I used an AI coding assistant (GitHub Copilot) to profile the raw files, draft the DuckDB SQL and Python, build the dashboard and draft this document. It was fast at the repetitive parts: spotting that the `Z` suffix maps exactly to `legacy_pos`, enumerating city variants, and wiring bootstrap CIs.

**How I checked it.**
1. An independent re-computation of all 12 answers in pandas straight from the raw CSVs (`src/validate.py`), sharing no code or SQL with the pipeline. It matches.
2. A row-count reconciliation from 340,249 raw rows to 316,981 (section 1).
3. Spot checks of duplicate pairs: the two copies line up to the second only after the +5:30 shift, which is how I know the UTC assumption is right and not just plausible.
4. Cross-checking the dashboard KPIs against the answer table, and the experiment's margin numbers against the Q6 build-up.

**One place it was wrong.** The first version of the experiment script computed night margin before store cost as `contribution_margin - store_cost`. `contribution_margin` already has store cost subtracted, so this subtracted it twice and reported night margin of -INR 78 per order in control and -INR 103 in the free group, and a free-delivery loss of INR -25.9 per user. That contradicted my own Q6 build-up (+INR 48.7 per night order before store cost), which is how I caught it. The right expression is `contribution_margin + store_cost`. Corrected figures: +INR 62.0 (control) and +37.3 (free) per order, and -INR 12.5 per assigned user. The direction of the conclusion was the same, but the size of the loss was overstated by half, and the CFO memo would have quoted a wrong number. A related pitfall I avoided only because I checked: a quick `duplicated()` on whole rows finds 1,133 duplicates, not 3,702.

**What I would not trust AI for here.** The choice to treat refund-by-order-time rather than refund-row-time, the reading of the cost sheet (store cost counted for empty store-nights), and the claim that a fading lift is a novelty effect and not noise. Those are judgements I made and checked against the data, not things to accept from generated text.

## 9. Walkthrough prep

*A cleaning decision.* UTC vs IST. Rows from the legacy POS are UTC; unconverted, 17,710 orders would be in the wrong night/day bucket, which directly changes the 00:00-04:00 window, the rider-cost hour and the experiment's night orders. I only deduplicated after converting, so both copies of an order line up.

*How margin is computed.* Net revenue = 22% x (GMV - discount) + delivery fee; minus hourly rider cost, INR 7 packaging, and INR 2,300 per night-enabled store per night since launch (56 nights x 16 stores), including store-nights with no orders, spread over each store's own night orders. Night total = -INR 631,513 over 29,343 orders = -21.52.

*Could the experiment result be wrong?* The +14.85% is real in the sense that randomisation holds, but it overstates the lasting effect: lift fades from +37% to about 0 by week 16. A longer test, or a holdout kept running, would settle whether it is novelty or a small lasting gain.
