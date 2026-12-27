"""Decision scenarios + bonus analyses (halo effect on day orders, 4-week night demand forecast).
Run after run_pipeline.py and experiment.py."""
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
con = duckdb.connect(str(OUT / "zippto.duckdb"), read_only=True)
rng = np.random.default_rng(7)
result = {}

# ------------------------------------------------------------------ 1. Scenarios (8 weeks, whole user base)
# Control-arm economics = what nights look like at the standard INR 25 fee. Order volume at the control rate = no novelty lift.
arm = con.execute("""
SELECT m.city, e.experiment_group g, count(*) n, avg(m.contribution_margin + m.store_cost) cm_ex
FROM orders_margin m JOIN experiment e USING (customer_id) WHERE m.segment = 'night' GROUP BY 1, 2""").df()
users = con.execute("""SELECT c.city, e.experiment_group g, count(*) u FROM experiment e JOIN customers c USING (customer_id) GROUP BY 1, 2""").df()
store_cost = con.execute("SELECT city, sum(store_cost_total) sc, count(*) stores FROM night_store_cost GROUP BY 1").df().set_index("city")
rows = []
for city in store_cost.index:
    ctrl = arm[(arm.city == city) & (arm.g == "control")].iloc[0]
    free = arm[(arm.city == city) & (arm.g == "free_delivery")].iloc[0]
    u = users[users.city == city].u.sum()
    u_c = users[(users.city == city) & (users.g == "control")].u.iloc[0]
    u_f = users[(users.city == city) & (users.g == "free_delivery")].u.iloc[0]
    actual_orders = arm[arm.city == city].n.sum()
    actual_cm_ex = (ctrl.n * ctrl.cm_ex + free.n * free.cm_ex)
    fee_orders = ctrl.n / u_c * u                      # all users on control pricing
    fee_cm_ex = fee_orders * ctrl.cm_ex
    free_orders = free.n / u_f * u                     # all users free delivery
    free_cm_ex = free_orders * free.cm_ex
    sc = store_cost.loc[city, "sc"]
    rows.append({"city": city, "store_cost": sc,
                 "actual_orders": actual_orders, "actual_cm_after_store": actual_cm_ex - sc,
                 "fee_restored_orders": fee_orders, "fee_restored_cm_ex_store": fee_cm_ex, "fee_restored_cm_after_store": fee_cm_ex - sc,
                 "free_for_all_orders": free_orders, "free_for_all_cm_after_store": free_cm_ex - sc,
                 "breakeven_orders_per_store_fee25": sc / store_cost.loc[city, "stores"] / ctrl.cm_ex,
                 "actual_orders_per_store": actual_orders / store_cost.loc[city, "stores"]})
sc_df = pd.DataFrame(rows)
tot = sc_df.drop(columns="city").sum()
tot["city"] = "ALL"
sc_df = pd.concat([sc_df, pd.DataFrame([tot])], ignore_index=True)
sc_df.to_csv(OUT / "scenarios.csv", index=False)
keep = sc_df[sc_df.city.isin(["Bengaluru", "Mumbai"])]
result["scenario_summary"] = {
    "status_quo_cm": float(sc_df.iloc[-1].actual_cm_after_store),
    "fee_restored_all_cities_cm": float(sc_df.iloc[-1].fee_restored_cm_after_store),
    "fee_restored_blr_mum_only_cm": float(keep.fee_restored_cm_after_store.sum()),
    "free_for_all_cm": float(sc_df.iloc[-1].free_for_all_cm_after_store),
}
print(sc_df.round(0).to_string())

# ------------------------------------------------------------------ 2. Halo: do night users order more during the day?
d = con.execute("""
WITH nc AS (SELECT DISTINCT customer_id FROM orders_margin WHERE segment = 'night'),
cnt AS (
  SELECT e.customer_id, e.experiment_group g, (nc.customer_id IS NOT NULL) AS night_user,
         count(*) FILTER (WHERE m.segment = 'pre-launch' AND NOT m.is_night) AS pre_day,
         count(*) FILTER (WHERE m.segment = 'day') AS post_day
  FROM experiment e LEFT JOIN nc USING (customer_id) LEFT JOIN orders_margin m ON m.customer_id = e.customer_id
  GROUP BY 1, 2, 3)
SELECT * FROM cnt""").df()
g = d.groupby("night_user")[["pre_day", "post_day"]].mean()
nu, ot = d[d.night_user], d[~d.night_user]
did = (nu.post_day.mean() - nu.pre_day.mean()) - (ot.post_day.mean() - ot.pre_day.mean())
dd_n = (nu.post_day - nu.pre_day).values
dd_o = (ot.post_day - ot.pre_day).values
se = np.sqrt(dd_n.var(ddof=1) / len(dd_n) + dd_o.var(ddof=1) / len(dd_o))
result["halo"] = {
    "night_users": int(len(nu)), "other_users": int(len(ot)),
    "night_users_day_orders_pre_8wk": float(nu.pre_day.mean()), "night_users_day_orders_post_8wk": float(nu.post_day.mean()),
    "other_users_day_orders_pre_8wk": float(ot.pre_day.mean()), "other_users_day_orders_post_8wk": float(ot.post_day.mean()),
    "post_gap_ratio": float(nu.post_day.mean() / ot.post_day.mean()), "pre_gap_ratio": float(nu.pre_day.mean() / ot.pre_day.mean()),
    "diff_in_diff_day_orders": float(did), "did_ci95": [float(did - 1.96 * se), float(did + 1.96 * se)],
    "did_p_value": float(2 * (1 - stats.norm.cdf(abs(did / se)))),
}
print(json.dumps(result["halo"], indent=1))

# ------------------------------------------------------------------ 3. Forecast: next 4 weeks of night orders
daily = con.execute("""SELECT order_date, city, count(*) n FROM orders_margin WHERE segment = 'night' GROUP BY 1, 2 ORDER BY 1""").df()
daily["order_date"] = pd.to_datetime(daily.order_date)
days = pd.date_range("2026-09-28", "2026-11-22")
fut_days = pd.date_range("2026-11-23", periods=28)


def design(idx, start=pd.Timestamp("2026-09-28")):
    t = (idx - start).days.values
    X = pd.DataFrame({"const": 1.0, "log_t": np.log(t + 7)}, index=idx)
    for k in range(1, 7):
        X[f"dow{k}"] = (idx.day_of_week.values == k).astype(float)
    return X


def fit_forecast(series, train_end, horizon_days, sims=2000):
    tr = series[series.index <= train_end]
    X = design(tr.index)
    m = sm.GLM(tr.values, X, family=sm.families.NegativeBinomial(alpha=0.02)).fit()
    fidx = pd.date_range(train_end + pd.Timedelta(days=1), periods=horizon_days)
    Xf = design(fidx)
    beta = rng.multivariate_normal(m.params.values, m.cov_params().values, size=sims)
    mu = np.exp(beta @ Xf.values.T)
    draws = rng.poisson(mu)
    return fidx, mu.mean(0), draws


tot = daily.groupby("order_date").n.sum().reindex(days).fillna(0)
# Backtest: train through Nov 8, predict Nov 9-22 (14 days), compare with seasonal-naive (last 7 days repeated) and flat mean
fidx, mu, _ = fit_forecast(tot, pd.Timestamp("2026-11-08"), 14)
act = tot.reindex(fidx).values
naive = np.tile(tot[tot.index <= "2026-11-08"].tail(7).values, 2)
mape = lambda p: float(np.mean(np.abs(p - act) / act) * 100)
wk_err = lambda p: float(abs(p.sum() - act.sum()) / act.sum() * 100)
result["forecast_backtest"] = {"model_daily_mape": mape(mu), "naive_daily_mape": mape(naive), "model_14d_total_error_pct": wk_err(mu),
                               "naive_14d_total_error_pct": wk_err(naive)}
print(result["forecast_backtest"])

frows, city_draws = [], {}
for city, g in daily.groupby("city"):
    s = g.set_index("order_date").n.reindex(days).fillna(0)
    fidx, mu, draws = fit_forecast(s, pd.Timestamp("2026-11-22"), 28)
    city_draws[city] = draws
    for i, dte in enumerate(fidx):
        frows.append({"date": dte, "city": city, "forecast": mu[i], "lo80": np.percentile(draws[:, i], 10), "hi80": np.percentile(draws[:, i], 90)})
all_draws = sum(city_draws.values())
for i, dte in enumerate(fut_days):
    frows.append({"date": dte, "city": "ALL", "forecast": all_draws[:, i].mean(), "lo80": np.percentile(all_draws[:, i], 10), "hi80": np.percentile(all_draws[:, i], 90)})
fc = pd.DataFrame(frows)
fc.to_csv(OUT / "forecast_daily.csv", index=False)
fc["week"] = ((fc.date - pd.Timestamp("2026-11-23")).dt.days // 7) + 1
wk = []
for city, draws in list(city_draws.items()) + [("ALL", all_draws)]:
    for w in range(4):
        s = draws[:, w * 7:(w + 1) * 7].sum(1)
        wk.append({"city": city, "week_start": (pd.Timestamp("2026-11-23") + pd.Timedelta(days=7 * w)).date().isoformat(),
                   "forecast": float(s.mean()), "lo80": float(np.percentile(s, 10)), "hi80": float(np.percentile(s, 90))})
wk = pd.DataFrame(wk)
wk.to_csv(OUT / "forecast_weekly.csv", index=False)
result["forecast_4wk_total"] = {"forecast": float(all_draws.sum(1).mean()), "lo80": float(np.percentile(all_draws.sum(1), 10)),
                                "hi80": float(np.percentile(all_draws.sum(1), 90))}
print(wk[wk.city == "ALL"].round(0).to_string(), result["forecast_4wk_total"])
hist = tot.reset_index().rename(columns={"index": "order_date", 0: "n"})
hist.columns = ["date", "orders"]
hist.to_csv(OUT / "night_daily_history.csv", index=False)
(OUT / "bonus_results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
