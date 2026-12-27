"""Builds docs/answer_table.md from outputs/answers.json, then renders report + memo to HTML and PDF (headless Edge/Chrome)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
DOCS, OUT = ROOT / "docs", ROOT / "outputs"
ans = json.loads((OUT / "answers.json").read_text())
A = {a["id"]: a["result"] for a in ans}


def fmt(n, d=2):
    return f"{n:,.{d}f}"


summary = {
    "Q1": f"**{A['Q1'][0]['delivered_orders']:,}** delivered orders",
    "Q2": "<br>".join(f"{r['rnk']}. {r['city']}: INR {fmt(r['net_gmv'])}" for r in A["Q2"]),
    "Q3": f"**{A['Q3'][0]['night_share_pct']}%** ({A['Q3'][0]['night_orders']:,} of {A['Q3'][0]['all_orders']:,})",
    "Q4": "<br>".join(f"{r['segment'].capitalize()}: INR {fmt(r['aov_gmv'])}" for r in A["Q4"]),
    "Q5": "<br>".join(f"{r['segment'].capitalize()}: {r['on_time_pct']}%" for r in A["Q5"]),
    "Q6": "<br>".join(f"{r['segment'].capitalize()}: INR {fmt(r['contribution_margin_per_order'])} per order" for r in A["Q6"]),
    "Q7": f"**{A['Q7'][0]['city']}**: INR {fmt(A['Q7'][0]['cm_per_night_order'])} per night order (then " +
          ", ".join(f"{r['city']} {fmt(r['cm_per_night_order'])}" for r in A["Q7"][1:]) + ")",
    "Q8": f"**{A['Q8'][0]['night_repeat_rate_pct']}%** ({A['Q8'][0]['repeaters']:,} of {A['Q8'][0]['night_customers']:,} night customers)",
    "Q9": "<br>".join(f"{r['segment'].capitalize()}: {r['refund_rate_pct']}%" for r in A["Q9"]),
    "Q10": f"**{A['Q10'][0]['duplicate_rows_removed']:,}** rows",
    "Q11": f"**{A['Q11'][0]['raw_utc_rows']:,}** rows",
    "Q12": f"Free delivery {A['Q12'][0]['free_orders_per_user']} vs control {A['Q12'][0]['control_orders_per_user']} night orders per assigned user; **lift {A['Q12'][0]['lift_pct']:+.2f}%**",
}
lines = ["# Answer table: the 12 business questions", "",
         "All answers are on cleaned, delivered orders, IST timestamps. Night = 00:00-04:00 IST. Since launch = on or after 28 Sep 2026 00:00 IST.",
         "Queries live in [`sql/02_answers.sql`](../sql/02_answers.sql) (tables built in [`sql/01_clean.sql`](../sql/01_clean.sql)) and are reproduced below. "
         "Every answer was independently re-computed in pandas from the raw CSVs by [`src/validate.py`](../src/validate.py).", "",
         "| # | Question | Answer |", "|---|---|---|"]
for a in ans:
    lines.append(f"| {a['id']} | {a['question']} | {summary[a['id']]} |")
lines += ["", "## Queries", ""]
for a in ans:
    lines += [f"### {a['id']}. {a['question']}", "", "```sql", a["sql"], "```", ""]
(DOCS / "answer_table.md").write_text("\n".join(lines), encoding="utf-8")

CSS = """<style>
body{font-family:'Segoe UI',Arial,sans-serif;font-size:10.5pt;line-height:1.4;color:#222;max-width:900px;margin:auto;padding:10px}
h1{font-size:20pt;color:#3b3b98;margin-bottom:4px} h2{font-size:14pt;color:#3b3b98;border-bottom:1px solid #ddd;padding-bottom:2px;margin-top:20px}
h3{font-size:11.5pt;margin-bottom:2px} table{border-collapse:collapse;width:100%;margin:8px 0;font-size:9.5pt}
th,td{border:1px solid #ccc;padding:3px 6px;text-align:left;vertical-align:top} th{background:#eef;} code,pre{font-size:8.5pt;background:#f6f6f6}
pre{padding:6px;white-space:pre-wrap;page-break-inside:avoid} img{max-width:100%} h2,h3{page-break-after:avoid} table,img{page-break-inside:avoid}
.memo body{font-size:9.5pt}
</style>"""
MEMO_CSS = "<style>body{font-size:9.6pt;line-height:1.3;padding:0;max-width:100%}h1{font-size:15pt;margin:0}h2{font-size:11pt;margin:8px 0 2px}p,li{margin:2px 0}ul,ol{margin:2px 0;padding-left:20px}table{font-size:8.8pt;margin:4px 0}@page{margin:12mm}</style>"


def render(md_path, html_path, extra_css=""):
    text = md_path.read_text(encoding="utf-8")
    body = markdown.markdown(text, extensions=["tables", "fenced_code"])
    html_path.write_text(f"<html><head><meta charset='utf-8'>{CSS}{extra_css}</head><body>{body}</body></html>", encoding="utf-8")


def to_pdf(html_path, pdf_path):
    browser = next((p for p in [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                                r"C:\Program Files\Google\Chrome\Application\chrome.exe"] if Path(p).exists()), shutil.which("chrome"))
    subprocess.run([browser, "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf_path}", html_path.as_uri()], check=True,
                   capture_output=True, timeout=120)


for name, css in [("report", ""), ("cfo_memo", MEMO_CSS)]:
    render(DOCS / f"{name}.md", DOCS / f"{name}.html", css)
    to_pdf(DOCS / f"{name}.html", DOCS / f"{name}.pdf")
    print("built", name)
