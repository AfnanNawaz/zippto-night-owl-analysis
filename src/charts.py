"""Charts for the report (docs/img/*.png). Run after run_pipeline.py, experiment.py, bonus.py."""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT, IMG = ROOT / "outputs", ROOT / "docs" / "img"
IMG.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 150})
NIGHT, DAY = "#3b3b98", "#f0932b"

# 1. Margin waterfall per order, night vs day
band = pd.read_csv(OUT / "ue_by_band.csv")
seg = band.groupby("segment").apply(lambda d: pd.Series({c: (d[c] * d.orders).sum() / d.orders.sum() for c in
                                                         ["net_revenue", "rider_cost", "packaging_cost", "store_cost", "cm_per_order"]}), include_groups=False)
fig, axes = plt.subplots(1, 2, figsize=(10, 3.6), sharey=True)
for ax, name, col in zip(axes, ["day", "night"], [DAY, NIGHT]):
    r = seg.loc[name]
    steps = [("Net revenue", r.net_revenue), ("Rider", -r.rider_cost), ("Packaging", -r.packaging_cost), ("Night store", -r.store_cost)]
    cum = 0
    for i, (lbl, v) in enumerate(steps):
        ax.bar(i, v, bottom=cum if i else 0, color=col if v > 0 else "#c0392b")
        ax.text(i, (cum + v if v > 0 else cum) + 3, f"{v:+.0f}".replace("-0", "0").replace("+0", "0") if abs(v) < 0.5 else f"{v:+.0f}", ha="center", fontsize=9)
        cum += v
    ax.bar(len(steps), r.cm_per_order, color="#27ae60" if r.cm_per_order > 0 else "#c0392b")
    ax.text(len(steps), max(r.cm_per_order, 0) + 3, f"{r.cm_per_order:+.1f}", ha="center", fontweight="bold")
    ax.set_xticks(range(5)); ax.set_xticklabels(["Net rev.", "Rider", "Packag.", "Store", "Margin"], fontsize=8)
    ax.axhline(0, color="k", lw=0.6); ax.set_title(f"{name.capitalize()} orders (INR per order)"); ax.set_ylim(-35, 160)
fig.tight_layout(); fig.savefig(IMG / "waterfall.png"); plt.close(fig)

# 2. Margin per order by hour
h = pd.read_csv(OUT / "ue_by_hour.csv")
fig, ax = plt.subplots(figsize=(7, 3.2))
ax.bar(h.hour_ist, h.cm_per_order, color=[NIGHT if x < 4 else DAY for x in h.hour_ist])
ax.axhline(0, color="k", lw=0.6); ax.set_xlabel("Hour of day (IST)"); ax.set_ylabel("INR / order"); ax.set_title("Contribution margin per order by hour, since launch")
fig.tight_layout(); fig.savefig(IMG / "margin_by_hour.png"); plt.close(fig)

# 3. Novelty
e = json.loads((OUT / "experiment_results.json").read_text())
wk = pd.DataFrame(e["novelty"]["weekly"])
fig, axes = plt.subplots(1, 2, figsize=(10, 3.4))
axes[0].plot(wk.week_no, wk.free, "o-", label="Free delivery", color=NIGHT)
axes[0].plot(wk.week_no, wk.control, "o-", label="Control", color=DAY)
axes[0].set_title("Night orders per assigned user, per week"); axes[0].set_xlabel("Week (9 = launch week)"); axes[0].legend()
axes[1].plot(wk.week_no, wk.lift_pct, "o-", color=NIGHT)
axes[1].fill_between(wk.week_no, wk.lift_lo, wk.lift_hi, alpha=0.2, color=NIGHT)
axes[1].axhline(0, color="k", lw=0.6); axes[1].axhline(e["night_orders_per_user"]["lift_pct"], color="grey", ls="--", lw=0.8)
axes[1].text(15.9, e["night_orders_per_user"]["lift_pct"] + 1.5, "8-week average +14.9%", ha="right", fontsize=8, color="grey")
axes[1].set_title("Weekly lift (%), 95% CI: the effect fades"); axes[1].set_xlabel("Week")
fig.tight_layout(); fig.savefig(IMG / "novelty.png"); plt.close(fig)

# 4. Scenarios per city
sc = pd.read_csv(OUT / "scenarios.csv")
sc = sc[sc.city != "ALL"]
x = range(len(sc))
fig, ax = plt.subplots(figsize=(8, 3.5))
w = 0.27
ax.bar([i - w for i in x], sc.actual_cm_after_store / 1e3, w, label="Status quo (free delivery)", color="#c0392b")
ax.bar(list(x), sc.fee_restored_cm_after_store / 1e3, w, label="INR 25 fee restored", color=NIGHT)
ax.bar([i + w for i in x], sc.free_for_all_cm_after_store / 1e3, w, label="Free for everyone", color="#95a5a6")
ax.set_xticks(list(x)); ax.set_xticklabels(sc.city); ax.axhline(0, color="k", lw=0.6)
ax.set_ylabel("INR thousand, 8 weeks"); ax.set_title("Night contribution after store cost, by city and policy"); ax.legend(fontsize=8)
fig.tight_layout(); fig.savefig(IMG / "scenarios.png"); plt.close(fig)

# 5. Forecast
hist = pd.read_csv(OUT / "night_daily_history.csv", parse_dates=["date"])
fd = pd.read_csv(OUT / "forecast_daily.csv", parse_dates=["date"])
fd = fd[fd.city == "ALL"]
fig, ax = plt.subplots(figsize=(8, 3.2))
ax.plot(hist.date, hist.orders, color=NIGHT, label="Actual")
ax.plot(fd.date, fd.forecast, color=DAY, label="Forecast")
ax.fill_between(fd.date, fd.lo80, fd.hi80, color=DAY, alpha=0.25, label="80% interval")
ax.set_title("Night orders per day, with 4-week forecast (status quo policy)"); ax.legend(fontsize=8)
fig.autofmt_xdate(); fig.tight_layout(); fig.savefig(IMG / "forecast.png"); plt.close(fig)
print("charts written")
