"""Run the full SQL pipeline in DuckDB and export results.

Usage: python src/run_pipeline.py   (expects the dataset unzipped into ./raw)
"""
import json
import re
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)

con = duckdb.connect(str(OUT / "zippto.duckdb"))
import os
os.chdir(ROOT)

con.execute((ROOT / "sql" / "01_clean.sql").read_text(encoding="utf-8"))
con.execute((ROOT / "sql" / "03_unit_economics.sql").read_text(encoding="utf-8"))

# Parse the 12 answer queries
text = (ROOT / "sql" / "02_answers.sql").read_text(encoding="utf-8")
blocks = re.split(r"(?m)^-- (Q\d+): ", text)[1:]
answers = []
for qid, body in zip(blocks[0::2], blocks[1::2]):
    title, _, rest = body.partition("\n")
    sql = "\n".join(l for l in rest.splitlines() if not l.startswith("--") or True).strip()
    query = re.sub(r"(?m)^--.*\n", "", rest).strip()
    df = con.execute(query).df()
    answers.append({"id": qid, "question": title.strip(), "sql": rest.strip(), "result": json.loads(df.to_json(orient="records"))})
    print(f"\n== {qid}: {title.strip()}\n{df.to_string(index=False)}")
(OUT / "answers.json").write_text(json.dumps(answers, indent=2, default=str), encoding="utf-8")

# Export tables used by the report and the dashboard
for t in ["dq_log", "ue_by_band", "ue_by_city", "ue_by_hour", "ue_night_by_arm", "ue_sensitivity", "night_store_cost"]:
    con.execute(f"COPY {t} TO '{(OUT / (t + '.csv')).as_posix()}' (HEADER, DELIMITER ',')")

con.execute(
    f"""COPY (
        SELECT m.order_id, m.customer_id, m.store_id, m.city, m.ist_ts, m.order_date, m.week_no, m.hour_ist, m.hour_band,
               m.segment, m.is_night, m.since_launch, m.gmv, m.discount, m.delivery_fee, m.refund_gmv, m.net_revenue,
               m.rider_cost, m.packaging_cost, m.store_cost, m.contribution_margin, m.on_time,
               COALESCE(e.experiment_group, 'unassigned') AS experiment_group
        FROM orders_margin m LEFT JOIN experiment e USING (customer_id)
    ) TO '{(OUT / 'orders_clean.parquet').as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)"""
)
print("\nDQ log\n", con.execute("SELECT * FROM dq_log ORDER BY id").df().to_string(index=False))
