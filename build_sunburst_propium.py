"""Sunburst of Propium projects: BHK -> sector -> project. Reads the local Propium DB (aiproperty)."""
import re
import subprocess

import pandas as pd
import plotly.express as px

SQL = """
select distinct p.project_id, p.project_name, s.sector_name, puc.configuration_name
from projects p
join project_locations pl on pl.project_id = p.project_id
join sectors s on s.sector_id = pl.sector_id
join project_unit_configurations puc on puc.project_id = p.project_id
where p.visible
"""

out = subprocess.run(
    ["psql", "-d", "aiproperty", "-A", "-F", "\t", "-t", "-c", SQL],
    capture_output=True, text=True, check=True,
).stdout
rows = [line.split("\t") for line in out.strip().splitlines()]
df = pd.DataFrame(rows, columns=["project_id", "project", "sector", "config"])


def bhk(name: str) -> str:
    m = re.search(r"(\d+)\s*BHK", name, re.I)
    return f"{m.group(1)} BHK" if m else "Other"


df["bhk"] = df["config"].map(bhk)
# A project with several variants of one BHK (3 BHK, 3 BHK + Servant) counts once under that BHK.
df = df.drop_duplicates(["project_id", "bhk"])
import plotly.graph_objects as go

order = sorted(df["bhk"].unique(), key=lambda b: (b == "Other", int(b.split()[0]) if b != "Other" else 0))
COLORS = ["#2a9d8f", "#e9c46a", "#f4a261", "#e76f51", "#6a8caf", "#8e7dbe", "#7bb661", "#b56576"]


def tree(bhk_name: str):
    """ids/labels/parents/values for one BHK: BHK -> sector -> project (each project counts 1)."""
    sub = df[df["bhk"] == bhk_name]
    ids, labels, parents, values = [bhk_name], [bhk_name], [""], [len(sub)]
    for sector, grp in sub.groupby("sector"):
        sid = f"{bhk_name}/{sector}"
        ids.append(sid); labels.append(f"{sector} ({len(grp)})"); parents.append(bhk_name); values.append(len(grp))
        for _, row in grp.iterrows():
            ids.append(f"{sid}/{row.project_id}"); labels.append(row.project); parents.append(sid); values.append(1)
    return ids, labels, parents, values


fig = go.Figure()
# Trace 0: overview of the BHK rings only (click one to open it). Then one trace per BHK.
fig.add_trace(go.Sunburst(
    ids=order, labels=[f"{b} ({(df.bhk == b).sum()})" for b in order], parents=[""] * len(order),
    values=[int((df.bhk == b).sum()) for b in order], branchvalues="total", sort=False,
    marker=dict(colors=COLORS[: len(order)]), textfont=dict(size=16),
    hovertemplate="<b>%{label}</b><extra></extra>", visible=True,
))
for k, b in enumerate(order):
    ids, labels, parents, values = tree(b)
    fig.add_trace(go.Sunburst(
        ids=ids, labels=labels, parents=parents, values=values, branchvalues="total",
        maxdepth=2, sort=True, insidetextorientation="radial",
        marker=dict(colors=[COLORS[k % len(COLORS)]] * len(ids), line=dict(width=1, color="white")),
        hovertemplate="<b>%{label}</b><br>Projects: %{value}<extra></extra>", visible=False,
    ))

buttons = [dict(label="All BHK", method="update", args=[{"visible": [True] + [False] * len(order)}])]
for k, b in enumerate(order):
    vis = [False] * (len(order) + 1)
    vis[k + 1] = True
    buttons.append(dict(label=f"{b} ({(df.bhk == b).sum()})", method="update", args=[{"visible": vis}]))

fig.update_layout(
    title="Propium projects: pick a BHK, click a sector to see its projects (click the centre to go back)",
    updatemenus=[dict(type="dropdown", buttons=buttons, x=0.0, y=1.0, xanchor="left", yanchor="top", active=0)],
    margin=dict(t=90, l=10, r=10, b=10), height=900,
)
fig.write_html("treemap/sunburst.html", include_plotlyjs="cdn", full_html=True)
print(df["bhk"].value_counts().to_dict(), df["project_id"].nunique(), "projects")
