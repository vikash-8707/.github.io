"""Treemap of Propium projects: pick a BHK, see its sectors as boxes, click a box for its projects.
Reads the local Propium DB (aiproperty). Sectors with 1-2 projects are grouped so no box is a sliver."""
import re
import subprocess

import pandas as pd
import plotly.graph_objects as go

SQL = """
select distinct p.project_id, p.project_name, s.sector_name, puc.configuration_name
from projects p
join project_locations pl on pl.project_id = p.project_id
join sectors s on s.sector_id = pl.sector_id
join project_unit_configurations puc on puc.project_id = p.project_id
where p.visible
"""
out = subprocess.run(["psql", "-d", "aiproperty", "-A", "-F", "\t", "-t", "-c", SQL],
                     capture_output=True, text=True, check=True).stdout
df = pd.DataFrame([l.split("\t") for l in out.strip().splitlines()],
                  columns=["project_id", "project", "sector", "config"])


def bhk(name: str) -> str:
    m = re.search(r"(\d+)\s*BHK", name, re.I)
    return f"{m.group(1)} BHK" if m else "Other"


df["bhk"] = df["config"].map(bhk)
df = df.drop_duplicates(["project_id", "bhk"])  # "3 BHK" and "3 BHK + Servant" count once
order = sorted(df["bhk"].unique(), key=lambda b: (b == "Other", int(b.split()[0]) if b != "Other" else 0))

import json

GROUP = "Other sectors (1-2 projects)"
GREY = "#e5e7eb"
LOW, HIGH = (219, 234, 254), (30, 64, 175)  # light blue -> deep blue, by project count


def shade(n: int, lo: int, hi: int) -> str:
    t = 0.0 if hi == lo else (n - lo) / (hi - lo)
    t = t ** 0.7
    return "#%02x%02x%02x" % tuple(round(a + (b - a) * t) for a, b in zip(LOW, HIGH))


def tree(b: str):
    sub = df[df["bhk"] == b]
    counts = sub.groupby("sector").size()
    small = set(counts[counts <= 2].index) if len(counts) > 25 else set()
    big = counts[~counts.index.isin(small)].sort_values(ascending=False)
    lo, hi = (int(big.min()), int(big.max())) if len(big) else (0, 1)
    ids, labels, parents, values, colors = [b], [b], [""], [len(sub)], ["#ffffff"]
    for sector, n in big.items():
        sid, color = f"{b}/{sector}", shade(int(n), lo, hi)
        ids.append(sid); labels.append(f"{sector} ({n})"); parents.append(b); values.append(int(n)); colors.append(color)
        for _, r in sub[sub.sector == sector].iterrows():
            ids.append(f"{sid}/{r.project_id}"); labels.append(r.project); parents.append(sid); values.append(1); colors.append(color)
    if small:
        rows = sub[sub.sector.isin(small)]
        gid = f"{b}/{GROUP}"
        ids.append(gid); labels.append(f"{GROUP} ({len(rows)})"); parents.append(b); values.append(len(rows)); colors.append(GREY)
        for _, r in rows.iterrows():
            ids.append(f"{gid}/{r.project_id}"); labels.append(f"{r.project} · {r.sector}"); parents.append(gid); values.append(1); colors.append(GREY)
    return ids, labels, parents, values, colors


totals = {b: int((df.bhk == b).sum()) for b in order}
LINE = dict(width=3, color="#ffffff")
HOVER = dict(bgcolor="#0f172a", font=dict(color="#ffffff", family="Inter, system-ui, sans-serif", size=13), bordercolor="#0f172a")
FONT = dict(family="Inter, system-ui, sans-serif", size=14)

traces = [go.Treemap(
    ids=order, labels=[f"<b>{b}</b><br>{totals[b]} project{'' if totals[b] == 1 else 's'}" for b in order], parents=[""] * len(order),
    values=[1] * len(order), branchvalues="total", sort=False,  # equal tiles: no BHK box is a sliver
    marker=dict(colors=[shade(totals[b], min(totals.values()), max(totals.values())) for b in order], line=LINE),
    textfont=dict(size=24, family=FONT["family"]), hoverlabel=HOVER,
    hoverinfo="skip", visible=True, pathbar=dict(visible=False), textposition="middle center",
)]
for b in order:
    ids, labels, parents, values, colors = tree(b)
    traces.append(go.Treemap(
        ids=ids, labels=labels, parents=parents, values=values, branchvalues="total",
        maxdepth=2, sort=True, marker=dict(colors=colors, line=LINE), textfont=FONT, hoverlabel=HOVER,
        hovertemplate="<b>%{label}</b><extra></extra>", visible=False,
        pathbar=dict(visible=True, thickness=30, textfont=dict(size=13, family=FONT["family"])),
    ))

layout = dict(margin=dict(t=4, l=0, r=0, b=0), paper_bgcolor="rgba(0,0,0,0)", font=FONT, height=640)
fig = go.Figure(data=traces, layout=layout)
n_projects, n_sectors = df["project_id"].nunique(), df["sector"].nunique()
pills = "".join(
    f'<button class="pill" data-i="{k + 1}">{b}<span>{totals[b]}</span></button>' for k, b in enumerate(order)
)

HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Propium Projects by BHK and Sector</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#0f172a;font-family:Inter,system-ui,sans-serif}
.wrap{max-width:1280px;margin:0 auto;padding:28px 24px 40px}
h1{font-size:26px;font-weight:700;margin:0 0 4px;letter-spacing:-.01em}.sub{color:#64748b;font-size:14px;margin:0 0 22px}
.stats{display:flex;gap:14px;flex-wrap:wrap;margin-bottom:20px}
.stat{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:14px 20px;min-width:150px}
.stat b{display:block;font-size:24px;font-weight:700;color:#1e40af}.stat span{font-size:12px;color:#64748b;text-transform:uppercase;letter-spacing:.05em}
.card{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:18px 18px 12px;box-shadow:0 1px 3px rgba(15,23,42,.05)}
.bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:14px}
.pill{border:1px solid #cbd5e1;background:#fff;color:#334155;font:500 13px Inter,sans-serif;padding:7px 14px;border-radius:999px;cursor:pointer;transition:.15s}
.pill span{margin-left:8px;font-size:11px;color:#64748b;background:#f1f5f9;border-radius:999px;padding:2px 7px}
.pill:hover{border-color:#1e40af;color:#1e40af}.pill.on{background:#1e40af;border-color:#1e40af;color:#fff}.pill.on span{background:rgba(255,255,255,.2);color:#fff}
.hint{color:#64748b;font-size:13px;margin:0 0 8px}.foot{color:#94a3b8;font-size:12px;margin-top:14px}
</style></head><body><div class="wrap">
<h1>Propium Projects by BHK and Sector</h1>
<p class="sub">Pick a BHK, then click a sector to see its projects.</p>
<div class="stats"><div class="stat"><b>__PROJECTS__</b><span>Projects</span></div>
<div class="stat"><b>__SECTORS__</b><span>Sectors</span></div><div class="stat"><b>__BHKS__</b><span>BHK types</span></div></div>
<div class="card"><div class="bar"><button class="pill on" data-i="0">All BHK</button>__PILLS__</div>
<p class="hint" id="hint">Click a BHK box or a tab above.</p><div id="chart"></div></div>
<p class="foot">A project with several variants of one BHK (for example 3 BHK and 3 BHK + Servant) is counted once. A project in more than one BHK appears under each.</p>
</div>
<script>
const fig=__FIG__;
Plotly.newPlot('chart',fig.data,fig.layout,{displayModeBar:false,responsive:true});
const n=fig.data.length, pills=[...document.querySelectorAll('.pill')];
function show(i){Plotly.restyle('chart',{visible:fig.data.map((_,k)=>k===i)});
 pills.forEach(p=>p.classList.toggle('on',+p.dataset.i===i));
 document.getElementById('hint').textContent=i===0?'Click a BHK box or a tab above.':'Click a sector box to see its projects. Use the path above the chart to go back.';}
pills.forEach(p=>p.onclick=()=>show(+p.dataset.i));
document.getElementById('chart').on('plotly_click',e=>{const pt=e.points[0];
 if(fig.data[0].visible!==false&&document.querySelector('.pill.on').dataset.i==='0'){const i=fig.data[0].ids.indexOf(pt.id);if(i>=0){show(i+1);return false;}}});
</script></body></html>"""

html = (HTML.replace("__FIG__", fig.to_json()).replace("__PILLS__", pills)
        .replace("__PROJECTS__", str(n_projects)).replace("__SECTORS__", str(n_sectors)).replace("__BHKS__", str(len(order))))
open("treemap/propium_treemap.html", "w").write(html)
print(totals, n_projects, n_sectors)
