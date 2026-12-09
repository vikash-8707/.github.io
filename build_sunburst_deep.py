"""Micro market -> BHK -> price band -> sector -> builder -> project (score). Local Propium DB (aiproperty)."""
import re
import subprocess
import sys

import pandas as pd
import plotly.graph_objects as go

SQL = """
select distinct p.project_id, p.project_name, coalesce(p.total_score, -1) as score,
       c.corridor_name, s.sector_name, puc.configuration_name,
       pp.current_price_min_sqft as price_sqft,
       coalesce(d.developer_name, 'Builder not available') as builder
from projects p
join project_locations pl on pl.project_id = p.project_id
join sectors s on s.sector_id = pl.sector_id
join corridors c on c.corridor_id = s.corridor_id
join project_unit_configurations puc on puc.project_id = p.project_id
left join project_pricing pp on pp.project_id = p.project_id
left join project_developer_mapping m on m.project_id = p.project_id and m.role = 'Primary'
left join developers d on d.developer_id = m.developer_id
where p.visible
"""
out = subprocess.run(["psql", "-d", "aiproperty", "-A", "-F", "\t", "-t", "-c", SQL],
                     capture_output=True, text=True, check=True).stdout
df = pd.DataFrame([l.split("\t") for l in out.strip().splitlines()],
                  columns=["pid", "project", "score", "market", "sector", "config", "price", "builder"])
df["score"] = df["score"].astype(float)
df["price"] = pd.to_numeric(df["price"].replace("", None), errors="coerce")


def bhk(name):
    m = re.search(r"(\d+)\s*BHK", name, re.I)
    return f"{m.group(1)} BHK" if m else "Other"


BANDS = [(0, 10000, "Below ₹10k/sqft"), (10000, 15000, "₹10k-15k/sqft"), (15000, 20000, "₹15k-20k/sqft"),
         (20000, 30000, "₹20k-30k/sqft"), (30000, 1e12, "Above ₹30k/sqft")]
NA = "Price not available"


def band(v):
    if pd.isna(v):
        return NA
    return next(label for lo, hi, label in BANDS if lo <= v < hi)


df["bhk"] = df["config"].map(bhk)
df["band"] = df["price"].map(band)
df = df.drop_duplicates(["pid", "bhk"])
band_order = [b[2] for b in BANDS] + [NA]
bhk_order = sorted(df["bhk"].unique(), key=lambda b: (b == "Other", int(b.split()[0]) if b != "Other" else 0))
markets = df.groupby("market").size().sort_values(ascending=False).index.tolist()
BASE = ["#2563eb", "#0d9488", "#7c3aed", "#db2777", "#ea580c", "#65a30d", "#0891b2", "#b45309", "#64748b"]
LEVELS = ["market", "bhk", "band", "sector", "builder", "project"]


def mix(hex_color, k):
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(round(255 + (c - 255) * k) for c in (r, g, b))


def score_color(score):
    if score < 0:
        return "#e5e7eb"
    t = min(score / 90, 1) ** 1.2
    return "#%02x%02x%02x" % tuple(round(a + (b - a) * t) for a, b in zip((254, 226, 226), (22, 163, 74)))


def tree(market, base):
    sub = df[df.market == market]
    ids, labels, parents, values, colors, custom = [market], [market], [""], [len(sub)], [base], [""]

    def add(pid_, label, parent, value, color, extra=""):
        ids.append(pid_); labels.append(label); parents.append(parent); values.append(value); colors.append(color); custom.append(extra)

    shade = {"bhk": 0.9, "band": 0.7, "sector": 0.55, "builder": 0.4}
    for b in bhk_order:
        s1 = sub[sub.bhk == b]
        if s1.empty:
            continue
        i1 = f"{market}/{b}"; add(i1, f"{b} ({len(s1)})", market, len(s1), mix(base, shade["bhk"]))
        for bd in band_order:
            s2 = s1[s1.band == bd]
            if s2.empty:
                continue
            i2 = f"{i1}/{bd}"; add(i2, f"{bd} ({len(s2)})", i1, len(s2), mix(base, shade["band"]) if bd != NA else "#e5e7eb")
            for sec, s3 in s2.groupby("sector"):
                i3 = f"{i2}/{sec}"; add(i3, f"{sec} ({len(s3)})", i2, len(s3), mix(base, shade["sector"]))
                for bl, s4 in s3.groupby("builder"):
                    i4 = f"{i3}/{bl}"; add(i4, f"{bl} ({len(s4)})", i3, len(s4), mix(base, shade["builder"]))
                    for _, r in s4.iterrows():
                        sc = "no score" if r.score < 0 else f"score {int(r.score)}"
                        add(f"{i4}/{r.pid}", f"{r.project}<br>{sc}", i4, 1, score_color(r.score), sc)
    return ids, labels, parents, values, colors


FONT = dict(family="Inter, system-ui, sans-serif", size=13)
HOVER = dict(bgcolor="#0f172a", font=dict(color="#fff", family=FONT["family"], size=13), bordercolor="#0f172a")
LINE = dict(width=2, color="#fff")
totals = {m: int((df.market == m).sum()) for m in markets}
traces = [go.Sunburst(
    ids=markets, labels=[f"<b>{m}</b><br>{totals[m]}" for m in markets], parents=[""] * len(markets), values=[1] * len(markets),
    branchvalues="total", sort=False, marker=dict(colors=BASE[: len(markets)], line=LINE),
    textfont=dict(size=15, color="#fff", family=FONT["family"]), insidetextorientation="horizontal", hoverinfo="skip", visible=True)]
for k, m in enumerate(markets):
    ids, labels, parents, values, colors = tree(m, BASE[k % len(BASE)])
    traces.append(go.Sunburst(ids=ids, labels=labels, parents=parents, values=values, branchvalues="total", maxdepth=2,
                              sort=False, marker=dict(colors=colors, line=LINE), textfont=FONT, insidetextorientation="radial",
                              hoverlabel=HOVER, hovertemplate="<b>%{label}</b><extra></extra>", visible=False))
fig = go.Figure(data=traces, layout=dict(margin=dict(t=4, l=0, r=0, b=0), paper_bgcolor="rgba(0,0,0,0)", font=FONT, height=760))

src = open("build_sunburst_propium.py").read()
tpl = src[src.index('HTML = """'):src.index('html = (HTML')]
exec(tpl)  # reuse page template
HTML = (HTML.replace("Propium Projects: BHK, Sector, Project", "Propium Projects: Micro Market, BHK, Price, Sector, Builder, Project")
        .replace("Start with a BHK, open its sectors, then open a sector to see its projects.",
                 "Micro market, then BHK, price, sector, builder, and the project with its score.")
        .replace("Click a BHK", "Click a micro market").replace("Click a sector to see its projects", "Keep clicking to go deeper: BHK, price, sector, builder, project"))
html = (HTML.replace("__FIG__", fig.to_json()).replace("__PROJECTS__", str(df.pid.nunique()))
        .replace("__SECTORS__", str(df.sector.nunique())).replace("__BHKS__", str(len(markets))))
html = html.replace("<span>BHK types</span>", "<span>Micro markets</span>")
open(sys.argv[1], "w").write(html)
print(totals, df.pid.nunique(), (df.band == NA).mean().round(2), (df.score < 0).mean().round(2))
