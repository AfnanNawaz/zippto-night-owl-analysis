"""M4 experiment readout: free delivery vs control for night orders. Reads outputs/zippto.duckdb (run run_pipeline.py first).
Writes outputs/experiment_results.json and charts in docs/."""
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
con = duckdb.connect(str(ROOT / "outputs" / "zippto.duckdb"), read_only=True)
rng = np.random.default_rng(42)

# One row per assigned user. Outcomes are over ALL assigned users (zeros included) = intent-to-treat.
users = con.execute("""
WITH n AS (
    SELECT customer_id, count(*) AS night_orders, sum(gmv) AS night_gmv, sum(refund_gmv) AS night_refund,
           sum(contribution_margin + store_cost) AS night_cm_ex_store, sum(contribution_margin) AS night_cm,
           sum(delivery_fee) AS night_fees
    FROM orders_margin WHERE segment = 'night' GROUP BY 1
), d AS (
    SELECT customer_id, count(*) AS day_orders, sum(gmv) AS day_gmv, sum(contribution_margin) AS day_cm
    FROM orders_margin WHERE segment = 'day' GROUP BY 1
), p AS (
    SELECT customer_id, count(*) AS pre_orders, sum(gmv) AS pre_gmv FROM orders_margin WHERE segment = 'pre-launch' GROUP BY 1
)
SELECT e.customer_id, e.experiment_group AS grp, c.city, c.signup_date,
       date_diff('day', c.signup_date, DATE '2026-09-28') AS tenure_days,
       COALESCE(n.night_orders, 0) AS night_orders, COALESCE(n.night_gmv, 0) AS night_gmv,
       COALESCE(n.night_refund, 0) AS night_refund, COALESCE(n.night_cm_ex_store, 0) AS night_cm_ex_store,
       COALESCE(n.night_fees, 0) AS night_fees,
       COALESCE(d.day_orders, 0) AS day_orders, COALESCE(d.day_cm, 0) AS day_cm,
       COALESCE(p.pre_orders, 0) AS pre_orders, COALESCE(p.pre_gmv, 0) AS pre_gmv
FROM experiment e JOIN customers c USING (customer_id)
LEFT JOIN n USING (customer_id) LEFT JOIN d USING (customer_id) LEFT JOIN p USING (customer_id)
""").df()
users["converted"] = (users.night_orders > 0).astype(int)
users["total_orders"] = users.night_orders + users.day_orders
f, c = users[users.grp == "free_delivery"], users[users.grp == "control"]
res = {"n": {"free_delivery": len(f), "control": len(c)}}


def boot_ratio_ci(x1, x0, n=4000):
    """Bootstrap CI for % lift in mean (users resampled)."""
    out = np.empty(n)
    for i in range(n):
        a = x1[rng.integers(0, len(x1), len(x1))].mean()
        b = x0[rng.integers(0, len(x0), len(x0))].mean()
        out[i] = a / b - 1
    return [float(np.percentile(out, 2.5) * 100), float(np.percentile(out, 97.5) * 100)]


def metric(name, x1, x0, lift=True, per="assigned user"):
    x1, x0 = np.asarray(x1, float), np.asarray(x0, float)
    t = stats.ttest_ind(x1, x0, equal_var=False)
    diff = x1.mean() - x0.mean()
    se = np.sqrt(x1.var(ddof=1) / len(x1) + x0.var(ddof=1) / len(x0))
    m = {"free": float(x1.mean()), "control": float(x0.mean()), "diff": float(diff),
         "diff_ci95": [float(diff - 1.96 * se), float(diff + 1.96 * se)], "p_value": float(t.pvalue), "unit": per}
    if lift and x0.mean() != 0:
        m["lift_pct"] = float((x1.mean() / x0.mean() - 1) * 100)
        m["lift_ci95_pct"] = boot_ratio_ci(x1, x0)
    res[name] = m
    return m


# ---------- 1. Randomisation checks ----------
chk = {}
tot = len(users)
chi = stats.chisquare([len(f), len(c)], [tot / 2, tot / 2])
chk["sample_ratio_mismatch"] = {"free_share": len(f) / tot, "chi2_p": float(chi.pvalue)}
ct = pd.crosstab(users.city, users.grp)
chk["city_balance_chi2_p"] = float(stats.chi2_contingency(ct)[1])
for col in ["tenure_days", "pre_orders", "pre_gmv"]:
    t = stats.ttest_ind(f[col], c[col], equal_var=False)
    chk[col] = {"free_mean": float(f[col].mean()), "control_mean": float(c[col].mean()), "p_value": float(t.pvalue),
                "std_diff": float((f[col].mean() - c[col].mean()) / np.sqrt((f[col].var() + c[col].var()) / 2))}
res["randomisation"] = chk

# Treatment actually delivered: night fee by arm
fee = con.execute("""SELECT e.experiment_group g, m.delivery_fee fee, count(*) n FROM orders_margin m JOIN experiment e USING (customer_id)
                     WHERE m.segment='night' GROUP BY 1,2 ORDER BY 1,2""").df()
res["night_fee_by_arm"] = fee.to_dict("records")

# ---------- 2. Effects ----------
metric("night_orders_per_user", f.night_orders, c.night_orders)
conv = (f.converted.sum(), len(f), c.converted.sum(), len(c))
p1, p0 = conv[0] / conv[1], conv[2] / conv[3]
se = np.sqrt(p1 * (1 - p1) / conv[1] + p0 * (1 - p0) / conv[3])
z = (p1 - p0) / np.sqrt((conv[0] + conv[2]) / (conv[1] + conv[3]) * (1 - (conv[0] + conv[2]) / (conv[1] + conv[3])) * (1 / conv[1] + 1 / conv[3]))
res["conversion"] = {"free": p1, "control": p0, "diff_pp": (p1 - p0) * 100, "diff_ci95_pp": [(p1 - p0 - 1.96 * se) * 100, (p1 - p0 + 1.96 * se) * 100],
                     "lift_pct": (p1 / p0 - 1) * 100, "p_value": float(2 * (1 - stats.norm.cdf(abs(z))))}
# frequency among converters (conditional, descriptive: selection after treatment)
fc, cc = f[f.converted == 1], c[c.converted == 1]
metric("orders_per_night_customer", fc.night_orders, cc.night_orders, per="night customer (post-treatment selection, descriptive)")
# AOV (order level, clustered by user -> bootstrap by user)
ord_ = con.execute("""SELECT m.customer_id, e.experiment_group g, m.gmv, m.contribution_margin + m.store_cost AS cm_ex_store
                      FROM orders_margin m JOIN experiment e USING (customer_id) WHERE m.segment='night'""").df()
for g in ["free_delivery", "control"]:
    pass
a1, a0 = ord_[ord_.g == "free_delivery"].gmv.values, ord_[ord_.g == "control"].gmv.values
t = stats.ttest_ind(a1, a0, equal_var=False)
se = np.sqrt(a1.var(ddof=1) / len(a1) + a0.var(ddof=1) / len(a0))
res["aov"] = {"free": float(a1.mean()), "control": float(a0.mean()), "diff": float(a1.mean() - a0.mean()),
              "diff_ci95": [float(a1.mean() - a0.mean() - 1.96 * se), float(a1.mean() - a0.mean() + 1.96 * se)],
              "p_value": float(t.pvalue), "lift_pct": float((a1.mean() / a0.mean() - 1) * 100)}
m1, m0 = ord_[ord_.g == "free_delivery"].cm_ex_store.values, ord_[ord_.g == "control"].cm_ex_store.values
res["margin_per_order_ex_store_cost"] = {"free": float(m1.mean()), "control": float(m0.mean()), "diff": float(m1.mean() - m0.mean()),
                                         "p_value": float(stats.ttest_ind(m1, m0, equal_var=False).pvalue)}
# margin per assigned user (before the fixed night store cost; store cost is fixed and the same in both arms)
metric("night_margin_per_user_ex_store", f.night_cm_ex_store, c.night_cm_ex_store, lift=False)
# Day-order cannibalisation and total margin per user
metric("day_orders_per_user", f.day_orders, c.day_orders)
metric("total_orders_per_user", f.total_orders, c.total_orders)
metric("day_margin_per_user", f.day_cm, c.day_cm, lift=False)
users["total_cm_ex_store"] = users.night_cm_ex_store + users.day_cm
metric("total_margin_per_user_ex_store", users[users.grp == "free_delivery"].total_cm_ex_store, users[users.grp == "control"].total_cm_ex_store, lift=False)

# CUPED-adjusted night orders per user, using pre-launch orders as the covariate
theta = np.cov(users.night_orders, users.pre_orders)[0, 1] / users.pre_orders.var()
users["adj"] = users.night_orders - theta * (users.pre_orders - users.pre_orders.mean())
res["night_orders_per_user_cuped"] = {"theta": float(theta), "diff": float(users[users.grp == "free_delivery"].adj.mean() - users[users.grp == "control"].adj.mean()),
                                      "p_value": float(stats.ttest_ind(users[users.grp == "free_delivery"].adj, users[users.grp == "control"].adj, equal_var=False).pvalue),
                                      "variance_reduction_pct": float((1 - users.adj.var() / users.night_orders.var()) * 100)}

# ---------- 3. Novelty effect: weekly night orders per assigned user ----------
wk = con.execute("""
SELECT week_no, e.experiment_group g, count(*) AS orders, count(DISTINCT m.customer_id) AS buyers
FROM orders_margin m JOIN experiment e USING (customer_id) WHERE m.segment = 'night' GROUP BY 1, 2 ORDER BY 1, 2""").df()
size = users.groupby("grp").size()
wk["per_user"] = wk.apply(lambda r: r.orders / size[r.g], axis=1)
wk["conv"] = wk.apply(lambda r: r.buyers / size[r.g], axis=1)
pv = wk.pivot(index="week_no", columns="g", values="per_user")
pv["lift_pct"] = (pv.free_delivery / pv.control - 1) * 100
# Per-week CI on lift via Poisson-ish normal approx on user-week counts
rows = []
wu = con.execute("""
SELECT m.customer_id, m.week_no, count(*) n FROM orders_margin m WHERE m.segment='night' GROUP BY 1,2""").df()
for w in sorted(wu.week_no.unique()):
    s = wu[wu.week_no == w].set_index("customer_id").n
    xf = users[users.grp == "free_delivery"].customer_id.map(s).fillna(0).values
    xc = users[users.grp == "control"].customer_id.map(s).fillna(0).values
    lo, hi = boot_ratio_ci(xf, xc, 1000)
    rows.append({"week_no": int(w), "free": float(xf.mean()), "control": float(xc.mean()), "lift_pct": float((xf.mean() / xc.mean() - 1) * 100),
                 "lift_lo": lo, "lift_hi": hi})
weekly = pd.DataFrame(rows)
sl = stats.linregress(weekly.week_no, weekly.lift_pct)
res["novelty"] = {"weekly": rows, "lift_trend_slope_pp_per_week": float(sl.slope), "lift_trend_p": float(sl.pvalue),
                  "first_half_lift_pct": float(weekly.head(4).free.sum() / weekly.head(4).control.sum() * 100 - 100),
                  "second_half_lift_pct": float(weekly.tail(4).free.sum() / weekly.tail(4).control.sum() * 100 - 100)}
# Also a user-level interaction test: group x week trend on user-week counts
import statsmodels.formula.api as smf
uw = users[["customer_id", "grp"]].merge(pd.DataFrame({"week_no": sorted(wu.week_no.unique())}), how="cross")
uw = uw.merge(wu, on=["customer_id", "week_no"], how="left").fillna({"n": 0})
uw["treat"] = (uw.grp == "free_delivery").astype(int)
uw["wk"] = uw.week_no - uw.week_no.mean()
mod = smf.ols("n ~ treat * wk", data=uw).fit(cov_type="cluster", cov_kwds={"groups": uw.customer_id})
res["novelty"]["interaction_treat_x_week"] = {"coef": float(mod.params["treat:wk"]), "p_value": float(mod.pvalues["treat:wk"])}

# ---------- 4. Heterogeneity by city ----------
het = []
for city, g in users.groupby("city"):
    a, b = g[g.grp == "free_delivery"].night_orders.values, g[g.grp == "control"].night_orders.values
    het.append({"city": city, "free": float(a.mean()), "control": float(b.mean()), "lift_pct": float((a.mean() / b.mean() - 1) * 100),
                "lift_ci95_pct": boot_ratio_ci(a, b, 1500), "p_value": float(stats.ttest_ind(a, b, equal_var=False).pvalue)})
res["by_city"] = het

# ---------- 5. Is free delivery worth it? Incremental economics (night store cost is fixed) ----------
n_f, n_c = len(f), len(c)
cm_f, cm_c = f.night_cm_ex_store.sum(), c.night_cm_ex_store.sum()
res["economics"] = {
    "night_cm_ex_store_per_user_free": float(cm_f / n_f), "night_cm_ex_store_per_user_control": float(cm_c / n_c),
    "per_user_delta": float(cm_f / n_f - cm_c / n_c),
    "fees_collected_per_user_free": float(f.night_fees.sum() / n_f), "fees_collected_per_user_control": float(c.night_fees.sum() / n_c),
}
# Scale to the whole base: all users free vs all control, 8 weeks
res["economics"]["projected_8wk_delta_all_users_inr"] = float((cm_f / n_f - cm_c / n_c) * tot)

# Margin delta bootstrap CI (per user)
bm = []
x1, x0 = f.night_cm_ex_store.values, c.night_cm_ex_store.values
for _ in range(3000):
    bm.append(x1[rng.integers(0, len(x1), len(x1))].mean() - x0[rng.integers(0, len(x0), len(x0))].mean())
res["economics"]["per_user_delta_ci95"] = [float(np.percentile(bm, 2.5)), float(np.percentile(bm, 97.5))]

# Same economics split into early (weeks 9-12) and late (weeks 13-16) to separate novelty from steady state
half = con.execute("""
SELECT customer_id, CASE WHEN week_no <= 12 THEN 'early' ELSE 'late' END AS per,
       count(*) AS n, sum(contribution_margin + store_cost) AS cm
FROM orders_margin WHERE segment = 'night' GROUP BY 1, 2""").df()
res["economics_by_period"] = {}
for per in ["early", "late"]:
    h = half[half.per == per].set_index("customer_id")
    r = {}
    for key, g in [("free", f), ("control", c)]:
        r[key + "_orders_per_user"] = float(g.customer_id.map(h.n).fillna(0).mean())
        r[key + "_cm_ex_store_per_user"] = float(g.customer_id.map(h.cm).fillna(0).mean())
    r["order_lift_pct"] = (r["free_orders_per_user"] / r["control_orders_per_user"] - 1) * 100
    r["cm_delta_per_user"] = r["free_cm_ex_store_per_user"] - r["control_cm_ex_store_per_user"]
    res["economics_by_period"][per] = r

# Minimum detectable effect for night orders per user (80% power)
sd = users.night_orders.std()
mde = (1.96 + 0.84) * sd * np.sqrt(1 / n_f + 1 / n_c)
res["mde_80pct_power"] = {"abs": float(mde), "pct_of_control": float(mde / c.night_orders.mean() * 100)}

(ROOT / "outputs" / "experiment_results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
weekly.to_csv(ROOT / "outputs" / "experiment_weekly.csv", index=False)
users.to_parquet(ROOT / "outputs" / "experiment_users.parquet")
print(json.dumps(res, indent=1))
