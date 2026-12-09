"""Sunburst of Propium projects: BHK ring first, click a BHK for its sectors, click a sector for its projects.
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

GROUP = "Other sectors (1-3 projects)"
GREY = "#e5e7eb"
BASE = ["#2563eb", "#0d9488", "#7c3aed", "#db2777", "#ea580c", "#65a30d", "#0891b2", "#64748b"]


def mix(hex_color: str, t: float) -> str:
    """t=0 -> very light tint, t=1 -> the full colour."""
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    k = 0.25 + 0.75 * t
    return "#%02x%02x%02x" % tuple(round(255 + (c - 255) * k) for c in (r, g, b))


def tree(b: str, base: str):
    sub = df[df["bhk"] == b]
    counts = sub.groupby("sector").size()
    small = set(counts[counts <= 3].index) if len(counts) > 25 else set()
    big = counts[~counts.index.isin(small)].sort_values(ascending=False)
    lo, hi = (int(big.min()), int(big.max())) if len(big) else (0, 1)
    ids, labels, parents, values, colors = [b], [b], [""], [len(sub)], [base]
    for sector, n in big.items():
        sid = f"{b}/{sector}"
        color = mix(base, 0.0 if hi == lo else ((int(n) - lo) / (hi - lo)) ** 0.7)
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
LINE = dict(width=2, color="#ffffff")
FONT = dict(family="Inter, system-ui, sans-serif", size=13)
HOVER = dict(bgcolor="#0f172a", font=dict(color="#ffffff", family=FONT["family"], size=13), bordercolor="#0f172a")

# Step 1: the BHK ring only, every BHK the same size so none is a sliver.
traces = [go.Sunburst(
    ids=order, labels=[f"<b>{b}</b><br>{totals[b]}" for b in order], parents=[""] * len(order),
    values=[1] * len(order), branchvalues="total", sort=False,
    marker=dict(colors=BASE[: len(order)], line=LINE), textfont=dict(size=17, color="#ffffff", family=FONT["family"]),
    insidetextorientation="horizontal", hoverinfo="skip", visible=True,
)]
# Step 2 and 3: one trace per BHK. Centre = BHK, ring = its sectors; click a sector for its projects.
for k, b in enumerate(order):
    ids, labels, parents, values, colors = tree(b, BASE[k % len(BASE)])
    traces.append(go.Sunburst(
        ids=ids, labels=labels, parents=parents, values=values, branchvalues="total",
        maxdepth=2, sort=True, marker=dict(colors=colors, line=LINE), textfont=FONT,
        insidetextorientation="radial", hoverlabel=HOVER, hovertemplate="<b>%{label}</b><extra></extra>", visible=False,
    ))

layout = dict(margin=dict(t=4, l=0, r=0, b=0), paper_bgcolor="rgba(0,0,0,0)", font=FONT, height=720)
fig = go.Figure(data=traces, layout=layout)
n_projects, n_sectors = df["project_id"].nunique(), df["sector"].nunique()
pills = "".join(
    f'<button class="pill" data-i="{k + 1}">{b}<span>{totals[b]}</span></button>' for k, b in enumerate(order)
)

HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Propium Projects: BHK, Sector, Project</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#0f172a;font-family:Inter,system-ui,sans-serif}
.wrap{max-width:1100px;margin:0 auto;padding:28px 24px 40px}
h1{font-size:26px;font-weight:700;margin:0 0 4px;letter-spacing:-.01em}.sub{color:#64748b;font-size:14px;margin:0 0 22px}
.stats{display:flex;gap:14px;flex-wrap:wrap;margin-bottom:20px}
.stat{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:14px 20px;min-width:150px}
.stat b{display:block;font-size:24px;font-weight:700;color:#1e40af}.stat span{font-size:12px;color:#64748b;text-transform:uppercase;letter-spacing:.05em}
.card{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:18px 18px 12px;box-shadow:0 1px 3px rgba(15,23,42,.05)}
.bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:14px}
.pill{border:1px solid #cbd5e1;background:#fff;color:#334155;font:500 13px Inter,sans-serif;padding:7px 14px;border-radius:999px;cursor:pointer;transition:.15s}
.pill span{margin-left:8px;font-size:11px;color:#64748b;background:#f1f5f9;border-radius:999px;padding:2px 7px}
.pill:hover{border-color:#1e40af;color:#1e40af}.pill.on{background:#1e40af;border-color:#1e40af;color:#fff}.pill.on span{background:rgba(255,255,255,.2);color:#fff}
.steps{display:flex;gap:18px;flex-wrap:wrap;color:#64748b;font-size:13px;margin:0 0 6px}.steps b{color:#0f172a}
.foot{color:#94a3b8;font-size:12px;margin-top:14px}
</style></head><body><div class="wrap">
<h1>Propium Projects: BHK, Sector, Project</h1>
<p class="sub">Start with a BHK, open its sectors, then open a sector to see its projects.</p>
<div class="stats"><div class="stat"><b>__PROJECTS__</b><span>Projects</span></div>
<div class="stat"><b>__SECTORS__</b><span>Sectors</span></div><div class="stat"><b>__BHKS__</b><span>BHK types</span></div></div>
<div class="card"><div class="bar"><button class="pill on" data-i="0">All BHK</button>__PILLS__</div>
<p class="steps" id="steps"><span><b>1.</b> Click a BHK</span></p><div id="chart"></div></div>
<p class="foot">A project with several variants of one BHK (for example 3 BHK and 3 BHK + Servant) is counted once. A project in more than one BHK appears under each.</p>
</div>
<script>
const fig=__FIG__;
Plotly.newPlot('chart',fig.data,fig.layout,{displayModeBar:false,responsive:true});
const pills=[...document.querySelectorAll('.pill')], steps=document.getElementById('steps');
function show(i){Plotly.restyle('chart',{visible:fig.data.map((_,k)=>k===i)});
 pills.forEach(p=>p.classList.toggle('on',+p.dataset.i===i));
 steps.innerHTML=i===0?'<span><b>1.</b> Click a BHK</span>':'<span><b>2.</b> Click a sector to see its projects</span><span><b>3.</b> Click the centre to go back one step, or use the tabs above</span>';}
pills.forEach(p=>p.onclick=()=>show(+p.dataset.i));
document.getElementById('chart').on('plotly_click',e=>{
 if(document.querySelector('.pill.on').dataset.i!=='0')return;
 const i=fig.data[0].ids.indexOf(e.points[0].id); if(i>=0){show(i+1);return false;}});
</script></body></html>"""

html = (HTML.replace("__FIG__", fig.to_json()).replace("__PILLS__", pills)
        .replace("__PROJECTS__", str(n_projects)).replace("__SECTORS__", str(n_sectors)).replace("__BHKS__", str(len(order))))
open("treemap/sunburst.html", "w").write(html)
print(totals, n_projects, n_sectors)
