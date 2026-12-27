"""Independent re-computation of the 12 answers in pandas straight from the raw CSVs (no DuckDB, no shared SQL).
Asserts agreement with outputs/answers.json. Run after run_pipeline.py."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
raw = pd.read_csv(ROOT / "raw/orders.csv", dtype=str, keep_default_na=False)
ans = {a["id"]: a["result"] for a in json.loads((ROOT / "outputs/answers.json").read_text())}


def close(a, b, tol=0.01):
    assert abs(a - b) <= tol, f"{a} != {b}"


o = raw.copy()
utc = o.created_at.str.endswith("Z")
ts = pd.to_datetime(o.created_at.str.replace("T", " ").str.replace("Z", ""))
o["ist"] = ts + pd.to_timedelta(np.where(utc, 330, 0), unit="m")
cmap = {"bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru", "mumbai": "Mumbai", "bombay": "Mumbai",
        "gurugram": "Gurugram", "gurgaon": "Gurugram", "hyderabad": "Hyderabad", "hyd": "Hyderabad"}
o["city"] = o.city.str.strip().str.lower().map(cmap)
assert o.city.notna().all()
for c in ["gmv", "discount", "delivery_fee", "delivered_minutes", "promised_minutes"]:
    o[c] = pd.to_numeric(o[c], errors="coerce")

dups = len(o) - o.order_id.nunique()
close(ans["Q10"][0]["duplicate_rows_removed"], dups, 0)
close(ans["Q11"][0]["raw_utc_rows"], utc.sum(), 0)

d = o.drop_duplicates("order_id")
d = d[~(d.is_test == "True")]
refunds = d[d.order_id.str.endswith("-R")].assign(base=lambda x: x.order_id.str[:-2]).groupby("base").gmv.sum().mul(-1)
d = d[~d.order_id.str.endswith("-R") & (d.status == "DELIVERED")].copy()
d["refund"] = d.order_id.map(refunds).fillna(0)
close(ans["Q1"][0]["delivered_orders"], len(d), 0)

d["night"] = d.ist.dt.hour < 4
s = d[d.ist >= "2026-09-28"].copy()
q2 = (s.gmv - s.refund).groupby(s.city).sum().sort_values(ascending=False)
for r in ans["Q2"]:
    close(r["net_gmv"], q2[r["city"]], 1)
assert list(q2.index) == [r["city"] for r in ans["Q2"]]
close(ans["Q3"][0]["night_share_pct"], s.night.mean() * 100)
for r in ans["Q4"]:
    close(r["aov_gmv"], s[s.night == (r["segment"] == "night")].gmv.mean())
s["ontime"] = s.delivered_minutes <= s.promised_minutes
for r in ans["Q5"]:
    close(r["on_time_pct"], s[s.night == (r["segment"] == "night")].ontime.mean() * 100)

rider = pd.read_csv(ROOT / "raw/cost_rider_by_hour.csv").set_index("hour").rider_cost_per_order
s["rev"] = 0.22 * (s.gmv - s.discount) + s.delivery_fee
s["cm0"] = s.rev - s.ist.dt.hour.map(rider) - 7.0
stores = pd.read_csv(ROOT / "raw/stores.csv")
nights = (pd.Timestamp("2026-11-22") - pd.Timestamp("2026-09-28")).days + 1
store_city = stores[stores.night_enabled].groupby("city").size() * nights * 2300.0
total_store = store_city.sum()
for r in ans["Q6"]:
    n = r["segment"] == "night"
    g = s[s.night == n]
    cm = (g.cm0.sum() - (total_store if n else 0)) / len(g)
    close(r["contribution_margin_per_order"], cm)
q7 = {c: (g.cm0.sum() - store_city[c]) / len(g) for c, g in s[s.night].groupby("city")}
for r in ans["Q7"]:
    close(r["cm_per_night_order"], q7[r["city"]])
assert min(q7, key=q7.get) == ans["Q7"][0]["city"]
n = s[s.night].groupby("customer_id").size()
close(ans["Q8"][0]["night_repeat_rate_pct"], (n >= 2).mean() * 100)
for r in ans["Q9"]:
    g = s[s.night == (r["segment"] == "night")]
    close(r["refund_rate_pct"], g.refund.sum() / g.gmv.sum() * 100)

exp = pd.read_csv(ROOT / "raw/experiment_assignment.csv")
cnt = s[s.night].groupby("customer_id").size()
exp["n"] = exp.customer_id.map(cnt).fillna(0)
m = exp.groupby("experiment_group").n.mean()
r = ans["Q12"][0]
close(r["free_orders_per_user"], m["free_delivery"], 1e-3)
close(r["control_orders_per_user"], m["control"], 1e-3)
close(r["lift_pct"], (m["free_delivery"] / m["control"] - 1) * 100, 0.01)
print("All 12 answers independently reproduced in pandas. nights since launch =", nights)
