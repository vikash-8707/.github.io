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
df["count"] = 1

fig = px.sunburst(
    df, path=["bhk", "sector", "project"], values="count",
    color="bhk",
    title="Propium projects: BHK, then sector, then projects",
)
fig.update_traces(hovertemplate="<b>%{label}</b><br>Projects: %{value}<extra></extra>")
fig.update_layout(margin=dict(t=50, l=0, r=0, b=0), height=850)
fig.write_html("treemap/sunburst.html", include_plotlyjs="cdn", full_html=True)
print(df["bhk"].value_counts().to_dict(), df["project_id"].nunique(), "projects")
