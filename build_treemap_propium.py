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

PALETTE = ["#8dd3c7", "#ffd966", "#bebada", "#fb8072", "#80b1d3", "#fdb462", "#b3de69", "#fccde5",
           "#bc80bd", "#ccebc5", "#f4a6a6", "#9ecae1"]
GROUP = "Other sectors (1-2 projects)"
GREY = "#cfd4da"


def tree(b: str):
    sub = df[df["bhk"] == b]
    counts = sub.groupby("sector").size()
    small = set(counts[counts <= 2].index) if len(counts) > 25 else set()
    ids, labels, parents, values, colors = [b], [b], [""], [len(sub)], ["#ffffff"]
    big = counts[~counts.index.isin(small)].sort_values(ascending=False)
    for i, (sector, n) in enumerate(big.items()):
        sid, color = f"{b}/{sector}", PALETTE[i % len(PALETTE)]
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


fig = go.Figure()
totals = {b: int((df.bhk == b).sum()) for b in order}
fig.add_trace(go.Treemap(
    ids=order, labels=[f"{b} ({totals[b]})" for b in order], parents=[""] * len(order),
    values=[totals[b] for b in order], branchvalues="total", sort=False,
    marker=dict(colors=PALETTE[: len(order)], line=dict(width=2, color="white")),
    textfont=dict(size=20), hovertemplate="<b>%{label}</b><extra></extra>", visible=True,
))
for b in order:
    ids, labels, parents, values, colors = tree(b)
    fig.add_trace(go.Treemap(
        ids=ids, labels=labels, parents=parents, values=values, branchvalues="total",
        maxdepth=2, sort=True, marker=dict(colors=colors, line=dict(width=2, color="white")),
        textfont=dict(size=15, color="#1f2933"), textposition="middle center",
        hovertemplate="<b>%{label}</b><br>Projects: %{value}<extra></extra>", visible=False,
        pathbar=dict(visible=True, thickness=28),
    ))

buttons = [dict(label=f"All BHK", method="update", args=[{"visible": [True] + [False] * len(order)}])]
for k, b in enumerate(order):
    vis = [False] * (len(order) + 1); vis[k + 1] = True
    buttons.append(dict(label=f"{b} ({totals[b]})", method="update", args=[{"visible": vis}]))

fig.update_layout(
    title="Propium projects by BHK: choose a BHK, then click a sector box to see its projects",
    updatemenus=[dict(type="dropdown", buttons=buttons, x=1.0, y=1.0, xanchor="right", yanchor="bottom")],
    margin=dict(t=110, l=8, r=8, b=8), height=860,
)
fig.write_html("treemap/propium_treemap.html", include_plotlyjs="cdn", full_html=True)
print(totals)
