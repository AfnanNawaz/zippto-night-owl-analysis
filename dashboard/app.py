"""Zippto Night Owl dashboard (Streamlit).  Run: streamlit run dashboard/app.py"""
import json
import re
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
st.set_page_config(page_title="Zippto Night Owl", layout="wide")


@st.cache_data
def load():
    df = pd.read_parquet(OUT / "orders_clean.parquet")
    df["ist_ts"] = pd.to_datetime(df.ist_ts)
    df["order_date"] = pd.to_datetime(df.order_date)
    return df


df = load()
exp = json.loads((OUT / "experiment_results.json").read_text())

# ---------------------------------------------------------------- filters
st.sidebar.header("Filters")
period = st.sidebar.radio("Period", ["Since launch (28 Sep)", "All 16 weeks", "Pre-launch only"], index=0)
seg = st.sidebar.radio("Order type", ["Both", "Night (00-04 IST)", "Day"], index=0)
cities = st.sidebar.multiselect("City", sorted(df.city.unique()), default=sorted(df.city.unique()))
bands = st.sidebar.multiselect("Hour band", sorted(df.hour_band.unique()), default=sorted(df.hour_band.unique()))
weeks = st.sidebar.slider("Week (1 = w/c 3 Aug)", int(df.week_no.min()), int(df.week_no.max()), (int(df.week_no.min()), int(df.week_no.max())))
groups = st.sidebar.multiselect("Experiment group", sorted(df.experiment_group.unique()), default=sorted(df.experiment_group.unique()))

f = df[df.city.isin(cities) & df.hour_band.isin(bands) & df.week_no.between(*weeks) & df.experiment_group.isin(groups)]
if period.startswith("Since"):
    f = f[f.since_launch]
elif period.startswith("Pre"):
    f = f[~f.since_launch]
if seg.startswith("Night"):
    f = f[f.is_night]
elif seg == "Day":
    f = f[~f.is_night]


def kpis(d):
    if d.empty:
        return dict(orders=0, gmv=0, aov=0, cm=0, repeat=0, ontime=0, refund=0, total_cm=0)
    per = d.groupby("customer_id").size()
    return dict(orders=len(d), gmv=d.gmv.sum(), aov=d.gmv.mean(), cm=d.contribution_margin.mean(), total_cm=d.contribution_margin.sum(),
                repeat=(per >= 2).mean() * 100, ontime=d.on_time.mean() * 100, refund=d.refund_gmv.sum() / d.gmv.sum() * 100)


k = kpis(f)
st.title("Zippto Night Owl: are late-night orders making or losing money?")
st.caption("Cleaned delivered orders, IST. Margin = 22% x (GMV - discount) + delivery fee - rider - packaging - night store cost (INR 2,300 per night-enabled store-night, incl. empty store-nights).")
c = st.columns(7)
c[0].metric("Orders", f"{k['orders']:,}")
c[1].metric("GMV", f"INR {k['gmv'] / 1e6:,.2f}M")
c[2].metric("AOV", f"INR {k['aov']:,.0f}")
c[3].metric("Margin / order", f"INR {k['cm']:,.1f}")
c[4].metric("Repeat rate (2+ orders)", f"{k['repeat']:.1f}%")
c[5].metric("On-time", f"{k['ontime']:.1f}%")
c[6].metric("Refund rate", f"{k['refund']:.2f}%")

tabs = st.tabs(["Trends", "Unit economics", "Drill-down", "Experiment", "Forecast", "Ask the data"])

# ---------------------------------------------------------------- Trends
with tabs[0]:
    if f.empty:
        st.warning("No orders for this filter combination.")
    else:
        w = f.assign(kind=f.is_night.map({True: "night", False: "day"})).groupby(["week_no", "kind"]).agg(
            orders=("order_id", "count"), gmv=("gmv", "sum"), aov=("gmv", "mean"), cm=("contribution_margin", "mean"),
            ontime=("on_time", "mean")).reset_index()
        a, b = st.columns(2)
        a.plotly_chart(px.bar(w, x="week_no", y="orders", color="kind", title="Orders per week"), use_container_width=True)
        b.plotly_chart(px.line(w, x="week_no", y="cm", color="kind", markers=True, title="Margin per order by week (INR)"), use_container_width=True)
        h = f.groupby("hour_ist").agg(orders=("order_id", "count"), cm=("contribution_margin", "mean")).reset_index()
        a, b = st.columns(2)
        a.plotly_chart(px.bar(h, x="hour_ist", y="orders", title="Orders by hour of day (IST)"), use_container_width=True)
        b.plotly_chart(px.bar(h, x="hour_ist", y="cm", title="Margin per order by hour (INR)"), use_container_width=True)
        a, b = st.columns(2)
        a.plotly_chart(px.line(w, x="week_no", y="aov", color="kind", markers=True, title="AOV by week (INR)"), use_container_width=True)
        b.plotly_chart(px.line(w.assign(ontime=w.ontime * 100), x="week_no", y="ontime", color="kind", markers=True, title="On-time % by week"), use_container_width=True)

# ---------------------------------------------------------------- Unit economics
with tabs[1]:
    sl = df[df.since_launch & df.city.isin(cities) & df.week_no.between(*weeks) & df.experiment_group.isin(groups)]
    sl = sl.assign(kind=sl.is_night.map({True: "night", False: "day"}))
    comp = sl.groupby("kind").agg(orders=("order_id", "count"), net_revenue=("net_revenue", "mean"), rider=("rider_cost", "mean"),
                                  packaging=("packaging_cost", "mean"), store=("store_cost", "mean"), cm=("contribution_margin", "mean")).reset_index()
    st.subheader("Margin build-up per order since launch (night vs day)")
    st.dataframe(comp.round(2), use_container_width=True, hide_index=True)
    fig = go.Figure()
    for _, r in comp.iterrows():
        fig.add_trace(go.Waterfall(name=r.kind, x=["Net revenue", "Rider", "Packaging", "Night store cost", "Contribution margin"],
                                   measure=["absolute", "relative", "relative", "relative", "total"],
                                   y=[r.net_revenue, -r.rider, -r.packaging, -r.store, r.cm], text=None))
    fig.update_layout(title="Waterfall per order (INR)", waterfallgroupgap=0.4)
    st.plotly_chart(fig, use_container_width=True)
    a, b = st.columns(2)
    band = sl.groupby(["hour_band"]).agg(orders=("order_id", "count"), cm=("contribution_margin", "mean")).reset_index()
    a.plotly_chart(px.bar(band, x="hour_band", y="cm", text_auto=".1f", title="Margin per order by hour band"), use_container_width=True)
    cc = sl[sl.is_night].groupby("city").agg(orders=("order_id", "count"), cm=("contribution_margin", "mean"), total=("contribution_margin", "sum")).reset_index()
    b.plotly_chart(px.bar(cc, x="city", y="cm", text_auto=".1f", title="Margin per NIGHT order by city"), use_container_width=True)
    st.caption("Night store cost is allocated by spreading each night-enabled store's cost (days since launch x INR 2,300) across its own night orders. City totals are exact.")

# ---------------------------------------------------------------- Drill-down
with tabs[2]:
    st.subheader("Drill-down: city -> store -> hour -> day (follows the sidebar filters)")
    if f.empty:
        st.warning("No orders for this filter combination.")
    else:
        def agg(d, by):
            return d.groupby(by).agg(orders=("order_id", "count"), gmv=("gmv", "sum"), aov=("gmv", "mean"),
                                     margin_per_order=("contribution_margin", "mean"), total_margin=("contribution_margin", "sum"),
                                     on_time_pct=("on_time", lambda x: x.mean() * 100), refund_pct=("refund_gmv", "sum")).reset_index()
        t1 = agg(f, "city"); t1["refund_pct"] = t1.city.map(f.groupby("city").apply(lambda d: d.refund_gmv.sum() / d.gmv.sum() * 100))
        st.dataframe(t1.round(2), use_container_width=True, hide_index=True)
        city_pick = st.selectbox("Drill into city", ["(none)"] + sorted(f.city.unique()))
        if city_pick != "(none)":
            fc = f[f.city == city_pick]
            t2 = agg(fc, "store_id"); t2["refund_pct"] = t2.store_id.map(fc.groupby("store_id").apply(lambda d: d.refund_gmv.sum() / d.gmv.sum() * 100))
            st.dataframe(t2.round(2), use_container_width=True, hide_index=True)
            store_pick = st.selectbox("Drill into store", ["(none)"] + sorted(fc.store_id.unique()))
            if store_pick != "(none)":
                fs = fc[fc.store_id == store_pick]
                t3 = agg(fs, "hour_ist"); t3["refund_pct"] = t3.hour_ist.map(fs.groupby("hour_ist").apply(lambda d: d.refund_gmv.sum() / d.gmv.sum() * 100))
                st.plotly_chart(px.bar(t3, x="hour_ist", y="orders", title=f"{store_pick}: orders by hour"), use_container_width=True)
                st.dataframe(t3.round(2), use_container_width=True, hide_index=True)
                day = fs.groupby("order_date").agg(orders=("order_id", "count"), margin=("contribution_margin", "sum")).reset_index()
                st.plotly_chart(px.line(day, x="order_date", y="orders", title=f"{store_pick}: orders per day"), use_container_width=True)

# ---------------------------------------------------------------- Experiment
with tabs[3]:
    st.subheader("Free night delivery vs control (since launch, intent-to-treat, 42,000 users)")
    e = exp
    r = st.columns(4)
    r[0].metric("Night orders / user (free)", f"{e['night_orders_per_user']['free']:.4f}")
    r[1].metric("Night orders / user (control)", f"{e['night_orders_per_user']['control']:.4f}")
    r[2].metric("Lift (95% CI)", f"{e['night_orders_per_user']['lift_pct']:+.1f}%", f"[{e['night_orders_per_user']['lift_ci95_pct'][0]:.1f}, {e['night_orders_per_user']['lift_ci95_pct'][1]:.1f}]", delta_color="off")
    r[3].metric("Night margin / user (ex store cost)", f"{e['night_margin_per_user_ex_store']['diff']:+.2f}", "free minus control", delta_color="off")
    wk = pd.DataFrame(e["novelty"]["weekly"])
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=wk.week_no, y=wk.lift_pct, mode="lines+markers", name="Lift %"))
    fig.add_trace(go.Scatter(x=wk.week_no, y=wk.lift_hi, mode="lines", line=dict(width=0), showlegend=False))
    fig.add_trace(go.Scatter(x=wk.week_no, y=wk.lift_lo, mode="lines", line=dict(width=0), fill="tonexty", fillcolor="rgba(0,100,200,0.2)", name="95% CI"))
    fig.add_hline(y=0, line_dash="dash")
    fig.update_layout(title="Weekly lift in night orders per user: a fading novelty effect", xaxis_title="Week", yaxis_title="% lift")
    st.plotly_chart(fig, use_container_width=True)
    st.plotly_chart(px.line(wk.melt(id_vars="week_no", value_vars=["free", "control"], var_name="arm", value_name="orders_per_user"),
                            x="week_no", y="orders_per_user", color="arm", markers=True, title="Night orders per assigned user per week"), use_container_width=True)
    rows = []
    for label, key in [("Conversion (>=1 night order)", "conversion"), ("AOV (INR)", "aov"), ("Night orders / user", "night_orders_per_user"),
                       ("Day orders / user", "day_orders_per_user"), ("Night margin / user ex store (INR)", "night_margin_per_user_ex_store"),
                       ("Total margin / user ex store (INR)", "total_margin_per_user_ex_store")]:
        m = e[key]
        ci = m.get("diff_ci95") or m.get("diff_ci95_pp")
        rows.append({"metric": label, "free": m["free"], "control": m["control"], "diff": m.get("diff", m.get("diff_pp")), "ci95_low": ci[0], "ci95_high": ci[1], "p_value": m["p_value"]})
    st.dataframe(pd.DataFrame(rows).round(4), use_container_width=True, hide_index=True)

# ---------------------------------------------------------------- Forecast
with tabs[4]:
    st.subheader("4-week night order forecast (status quo: free delivery continues)")
    fw = pd.read_csv(OUT / "forecast_weekly.csv")
    hist = pd.read_csv(OUT / "night_daily_history.csv", parse_dates=["date"])
    fd = pd.read_csv(OUT / "forecast_daily.csv", parse_dates=["date"])
    pick = st.selectbox("City", ["ALL"] + sorted(set(fd.city) - {"ALL"}))
    d = fd[fd.city == pick]
    if pick == "ALL":
        h = hist
    else:
        h = df[df.is_night & df.since_launch & (df.city == pick)].groupby("order_date").size().reset_index(name="orders").rename(columns={"order_date": "date"})
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=h.date, y=h.orders, name="actual"))
    fig.add_trace(go.Scatter(x=d.date, y=d.forecast, name="forecast"))
    fig.add_trace(go.Scatter(x=d.date, y=d.hi80, line=dict(width=0), showlegend=False))
    fig.add_trace(go.Scatter(x=d.date, y=d.lo80, line=dict(width=0), fill="tonexty", fillcolor="rgba(255,127,14,0.2)", name="80% interval"))
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(fw[fw.city == pick].round(0), use_container_width=True, hide_index=True)

# ---------------------------------------------------------------- Ask the data
with tabs[5]:
    st.subheader("Ask the data")
    st.caption("A rule-based question router (no LLM, no network): it maps your question to a vetted SQL query on the cleaned orders and shows the SQL it ran.")
    con = duckdb.connect()
    con.register("o", df)
    LAUNCH = "since_launch"
    catalog = [
        (r"how many.*(deliver|order)", "Delivered orders after cleaning (16 weeks)", "SELECT count(*) AS delivered_orders FROM o"),
        (r"net gmv|gmv by city|city.*gmv", "Net GMV by city since launch", f"SELECT city, round(sum(gmv-refund_gmv)) AS net_gmv FROM o WHERE {LAUNCH} GROUP BY 1 ORDER BY 2 DESC"),
        (r"share|night orders? (%|percent)", "Night share of orders since launch", f"SELECT round(100.0*avg(is_night::INT),2) AS night_share_pct FROM o WHERE {LAUNCH}"),
        (r"aov|average order", "AOV night vs day", f"SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END seg, round(avg(gmv),2) aov FROM o WHERE {LAUNCH} GROUP BY 1"),
        (r"on.?time|late", "On-time % night vs day", f"SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END seg, round(100*avg(on_time::INT),2) on_time_pct FROM o WHERE {LAUNCH} GROUP BY 1"),
        (r"worst city|most negative|city.*margin|margin.*city", "Margin per night order by city", f"SELECT city, round(avg(contribution_margin),2) cm_per_night_order, count(*) orders FROM o WHERE {LAUNCH} AND is_night GROUP BY 1 ORDER BY 2"),
        (r"margin|profit|contribution|money", "Margin per order night vs day", f"SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END seg, round(avg(contribution_margin),2) cm_per_order, round(sum(contribution_margin)) total_cm FROM o WHERE {LAUNCH} GROUP BY 1"),
        (r"repeat", "Night repeat rate", f"WITH c AS (SELECT customer_id, count(*) n FROM o WHERE {LAUNCH} AND is_night GROUP BY 1) SELECT round(100.0*avg((n>=2)::INT),2) night_repeat_pct, count(*) night_customers FROM c"),
        (r"refund", "Refund rate night vs day", f"SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END seg, round(100*sum(refund_gmv)/sum(gmv),2) refund_rate_pct FROM o WHERE {LAUNCH} GROUP BY 1"),
        (r"week", "Night orders and margin by week", "SELECT week_no, count(*) night_orders, round(avg(contribution_margin),2) cm_per_order FROM o WHERE is_night AND since_launch GROUP BY 1 ORDER BY 1"),
        (r"store", "Night orders and margin by store", f"SELECT store_id, city, count(*) night_orders, round(avg(contribution_margin),2) cm_per_order FROM o WHERE {LAUNCH} AND is_night GROUP BY 1,2 ORDER BY 4"),
        (r"hour", "Orders and margin by hour", f"SELECT hour_ist, count(*) orders, round(avg(contribution_margin),2) cm_per_order FROM o WHERE {LAUNCH} GROUP BY 1 ORDER BY 1"),
        (r"experiment|free|lift|control", "Night orders per assigned user by group", f"WITH u AS (SELECT customer_id, any_value(experiment_group) g, count(*) FILTER (WHERE is_night AND {LAUNCH}) n FROM o GROUP BY 1) SELECT g, count(*) users, round(avg(n),4) night_orders_per_user FROM u GROUP BY 1"),
    ]
    q = st.text_input("Ask e.g. 'which city loses the most per night order?' or 'refund rate'", "")
    if q:
        hit = next(((t, s) for p, t, s in catalog if re.search(p, q.lower())), None)
        if hit:
            st.markdown(f"**Interpreted as:** {hit[0]}")
            st.code(hit[1], language="sql")
            st.dataframe(con.execute(hit[1]).df(), use_container_width=True, hide_index=True)
        else:
            st.info("I could not map that. Try: orders, net gmv by city, night share, aov, on-time, margin, worst city, repeat, refund, week, store, hour, experiment.")
