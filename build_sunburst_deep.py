"""Deep sunburst: micro market -> BHK -> price band -> sector -> builder -> project (4 score types).
Reads the local Propium DB (aiproperty). Usage: python3 build_sunburst_deep.py treemap/sunburst_deep.html"""
import json
import re
import subprocess
import sys

import pandas as pd
import plotly.graph_objects as go

SQL = """
select distinct p.project_id, p.project_name, coalesce(p.total_score, -1) as score,
       c.corridor_name, s.sector_name, puc.configuration_name,
       round(pp.current_price_min_sqft * puc.super_area_sqft / 10000000.0, 3) as price_cr,
       coalesce(d.developer_name, 'Builder not available') as builder,
       (select max(a.aspect_score) from project_aspect_scores a join scoring_aspects sa on sa.id = a.aspect_id
         where a.project_id = p.project_id and sa.name = 'Location') as s_loc,
       (select max(a.aspect_score) from project_aspect_scores a join scoring_aspects sa on sa.id = a.aspect_id
         where a.project_id = p.project_id and sa.name = 'Product Quality') as s_prod,
       (select max(a.aspect_score) from project_aspect_scores a join scoring_aspects sa on sa.id = a.aspect_id
         where a.project_id = p.project_id and sa.name = 'Investment Potential') as s_inv,
       (select max(a.aspect_score) from developer_aspect_scores a join scoring_aspects sa on sa.id = a.aspect_id
         where a.developer_id = d.developer_id and sa.name = 'Builder Credibility') as s_bld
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
                  columns=["pid", "project", "score", "market", "sector", "config", "price", "builder",
                           "s_loc", "s_prod", "s_inv", "s_bld"])
for c in ("score", "price", "s_loc", "s_prod", "s_inv", "s_bld"):
    df[c] = pd.to_numeric(df[c].replace("", None), errors="coerce")
df["score"] = df["score"].fillna(-1)


def bhk(name):
    m = re.search(r"(\d+)\s*BHK", name, re.I)
    return f"{m.group(1)} BHK" if m else "Other"


BANDS = [(0, 1, "Below ₹1 Cr"), (1, 3, "₹1-3 Cr"), (3, 5, "₹3-5 Cr"), (5, 7.5, "₹5-7.5 Cr"),
         (7.5, 10, "₹7.5-10 Cr"), (10, 15, "₹10-15 Cr"), (15, 1e9, "Above ₹15 Cr")]
NA = "Price not available"
df["bhk"] = df["config"].map(bhk)
df["band"] = df["price"].map(lambda v: NA if pd.isna(v) else next(b[2] for b in BANDS if b[0] <= v < b[1]))
df = df.sort_values("price", na_position="last").drop_duplicates(["pid", "bhk"])  # cheapest variant of a BHK
band_order = [b[2] for b in BANDS] + [NA]
bhk_order = sorted(df["bhk"].unique(), key=lambda b: (b == "Other", int(b.split()[0]) if b != "Other" else 0))
markets = df.groupby("market").size().sort_values(ascending=False).index.tolist()
BASE = ["#2563eb", "#0d9488", "#7c3aed", "#db2777", "#ea580c", "#65a30d", "#0891b2", "#b45309", "#64748b"]


def num(v):
    return None if pd.isna(v) else int(round(v))


# Builder Credibility is a builder-level score; if missing, it is what is left of the 100-point total.
PROJ = {}
for _, r in df.drop_duplicates("pid").iterrows():
    parts = {"loc": num(r.s_loc), "prod": num(r.s_prod), "inv": num(r.s_inv), "bld": num(r.s_bld)}
    if parts["bld"] is None and r.score >= 0 and None not in (parts["loc"], parts["prod"], parts["inv"]):
        parts["bld"] = max(0, min(25, int(r.score) - parts["loc"] - parts["prod"] - parts["inv"]))
    PROJ[str(r.pid)] = {"name": r.project, "total": None if r.score < 0 else int(r.score), **parts}


def mix(hex_color, k):
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(round(255 + (c - 255) * k) for c in (r, g, b))


def score_color(score):
    if score < 0:
        return "#e5e7eb"
    t = min(score / 90, 1) ** 1.2
    return "#%02x%02x%02x" % tuple(round(a + (b - a) * t) for a, b in zip((220, 252, 231), (22, 163, 74)))


def text_color(hex_color):
    """Dark text on light fills, white text on dark fills (WCAG-style relative luminance)."""
    chan = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in chan]
    lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return "#0f172a" if lum > 0.18 else "#ffffff"


def wrap(text, width=16, lines=3):
    words, out_lines, line = text.split(), [], ""
    for w in words:
        if line and len(line) + 1 + len(w) > width:
            out_lines.append(line); line = w
        else:
            line = f"{line} {w}".strip()
    out_lines.append(line)
    if len(out_lines) > lines:
        out_lines = out_lines[:lines]; out_lines[-1] = out_lines[-1].rstrip(".") + "…"
    return "<br>".join(out_lines)


def hover_for(pid):
    p = PROJ[pid]
    f = lambda v: "-" if v is None else f"{v}/25"
    total = "no score" if p["total"] is None else f"{p['total']}/100"
    return (f"<b>{p['name']}</b><br>Total score: {total}<br>Location: {f(p['loc'])}<br>Builder Credibility: {f(p['bld'])}"
            f"<br>Product Quality: {f(p['prod'])}<br>Investment Potential: {f(p['inv'])}")


def tree(market, base):
    sub = df[df.market == market]
    n = {"ids": [market], "labels": [market], "parents": [""], "values": [len(sub)], "colors": [base], "tcolors": [text_color(base)], "hover": [market]}

    def add(i, label, parent, value, color, hover=None):
        n["ids"].append(i); n["labels"].append(label); n["parents"].append(parent)
        n["values"].append(value); n["colors"].append(color); n["tcolors"].append(text_color(color)); n["hover"].append(hover or label.replace("<br>", " "))

    shade = {"bhk": 0.9, "band": 0.7, "sector": 0.55, "builder": 0.4}
    for b in reversed(bhk_order):
        s1 = sub[sub.bhk == b]
        if s1.empty:
            continue
        i1 = f"{market}/{b}"; add(i1, f"{b} ({len(s1)})", market, len(s1), mix(base, shade["bhk"]))
        for bd in reversed(band_order):
            s2 = s1[s1.band == bd]
            if s2.empty:
                continue
            i2 = f"{i1}/{bd}"
            add(i2, wrap(f"{bd} ({len(s2)})", 18), i1, len(s2), mix(base, shade["band"]) if bd != NA else "#e5e7eb", f"{bd} ({len(s2)})")
            for sec, s3 in reversed(list(s2.groupby("sector"))):
                i3 = f"{i2}/{sec}"; add(i3, f"{sec} ({len(s3)})", i2, len(s3), mix(base, shade["sector"]))
                for bl, s4 in reversed(list(s3.groupby("builder"))):
                    i4 = f"{i3}/{bl}"; add(i4, wrap(f"{bl} ({len(s4)})", 18), i3, len(s4), mix(base, shade["builder"]), f"{bl} ({len(s4)})")
                    for _, r in s4.iloc[::-1].iterrows():
                        sc = "no score" if r.score < 0 else f"Score {int(r.score)}"
                        add(f"{i4}/{r.pid}", f"<b>{wrap(r.project, 16, 3)}</b><br>{sc}", i4, 1, score_color(r.score), hover_for(str(r.pid)))
    # Slivers get no printed label (it would spill over the neighbours); hover still names them.
    idx = {i: k for k, i in enumerate(n["ids"])}
    n["text"] = []
    for k, (i, label, parent) in enumerate(zip(n["ids"], n["labels"], n["parents"])):
        share = 1 if not parent else n["values"][k] / n["values"][idx[parent]]
        n["text"].append("" if share < 0.04 else label)
    return n


FONT = dict(family="Inter, system-ui, sans-serif", size=12)
HOVER = dict(bgcolor="#0f172a", font=dict(color="#fff", family=FONT["family"], size=13), bordercolor="#0f172a", align="left")
LINE = dict(width=2, color="#fff")
totals = {m: int((df.market == m).sum()) for m in markets}
rev = markets[::-1]
traces = [go.Sunburst(
    ids=rev, labels=[f"<b>{m}</b><br>{totals[m]} projects" for m in rev], parents=[""] * len(rev), values=[1] * len(rev),
    branchvalues="total", sort=False, rotation=90, marker=dict(colors=[BASE[markets.index(m) % len(BASE)] for m in rev], line=LINE),
    textfont=dict(size=16, color=[text_color(BASE[markets.index(m) % len(BASE)]) for m in rev], family=FONT["family"]), insidetextorientation="horizontal", hoverinfo="skip", visible=True)]
for k, m in enumerate(markets):
    n = tree(m, BASE[k % len(BASE)])
    traces.append(go.Sunburst(
        ids=n["ids"], labels=n["labels"], parents=n["parents"], values=n["values"], branchvalues="total", maxdepth=2, sort=False,
        text=n["text"], textinfo="text", rotation=90,
        marker=dict(colors=n["colors"], line=LINE), textfont=dict(size=13, family=FONT["family"], color=n["tcolors"]), meta=n["tcolors"],
        insidetextorientation="radial", hoverlabel=HOVER, hovertext=n["hover"], hoverinfo="text", visible=False))
fig = go.Figure(data=traces, layout=dict(margin=dict(t=4, l=0, r=0, b=0), paper_bgcolor="rgba(0,0,0,0)", font=FONT, height=780,
                                         uniformtext=dict(minsize=10, mode="hide")))

HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Propium Projects: Micro Market, BHK, Price, Sector, Builder, Project</title>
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
.card{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:18px 18px 12px;box-shadow:0 1px 3px rgba(15,23,42,.05);margin-bottom:18px}
.crumb{display:flex;flex-wrap:wrap;align-items:center;gap:6px;font-size:13px;margin:0 0 6px;color:#94a3b8;min-height:28px}
.crumb a{color:#1e40af;cursor:pointer;padding:3px 8px;border-radius:6px;background:#eff6ff}.crumb a:hover{background:#dbeafe}
.crumb .cur{font-weight:600;color:#0f172a;padding:3px 8px}.crumb i{font-style:normal}
.hint{color:#64748b;font-size:13px;margin:0 0 4px}
#stage{position:relative}
#center{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:290px;text-align:center;pointer-events:none;display:none}
#center{--fg:#0f172a;--muted:#475569;--accent:#1e40af}#center .step{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--accent);margin-bottom:8px}
#center .row{font-size:13px;line-height:1.4;color:var(--fg);margin:2px 0}#center .row small{color:var(--muted);margin-right:5px;font-size:10px;text-transform:uppercase;letter-spacing:.04em}
#center .row.last{font-weight:700}#center .next{margin-top:9px;font-size:11px;color:var(--muted)}
table{width:100%;border-collapse:collapse;font-size:13px}th{text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:#64748b;padding:8px 10px;border-bottom:1px solid #e2e8f0}
td{padding:9px 10px;border-bottom:1px solid #f1f5f9;vertical-align:middle}td.name{font-weight:600}
.sc{display:flex;align-items:center;gap:8px}.bar{flex:1;height:7px;background:#eef2f7;border-radius:99px;overflow:hidden;min-width:60px}.bar i{display:block;height:100%;background:#16a34a;border-radius:99px}
.tot{font-weight:700;color:#15803d}.muted{color:#94a3b8}
#scores{overflow-x:auto;-webkit-overflow-scrolling:touch}#scores table{min-width:560px}
.foot{color:#94a3b8;font-size:12px;margin-top:6px}
@media (max-width:640px){.wrap{padding:16px 12px 28px}h1{font-size:20px}.sub{font-size:13px;margin-bottom:14px}
.stats{gap:8px}.stat{flex:1;min-width:0;padding:10px 12px}.stat b{font-size:20px}
.card{padding:12px 10px 8px}.crumb{font-size:12px;gap:4px}.crumb a,.crumb .cur{padding:2px 6px}td,th{padding:7px 8px}}
</style></head><body><div class="wrap">
<h1>Propium Projects: Micro Market, BHK, Price, Sector, Builder, Project</h1>
<p class="sub">Click through the levels. At the last level you see each project with its four scores.</p>
<div class="stats"><div class="stat"><b>__PROJECTS__</b><span>Projects</span></div><div class="stat"><b>__SECTORS__</b><span>Sectors</span></div>
<div class="stat"><b>__MARKETS__</b><span>Micro markets</span></div></div>
<div class="card"><div class="crumb" id="crumb"></div><p class="hint" id="hint"></p>
<div id="stage"><div id="chart"></div></div></div>
<div class="card" id="scores" style="display:none"><div id="scores-title" style="font-weight:600;margin-bottom:8px"></div>
<table><thead><tr><th>Project</th><th>Total /100</th><th>Location /25</th><th>Builder Credibility /25</th><th>Product Quality /25</th><th>Investment Potential /25</th></tr></thead><tbody id="rows"></tbody></table></div>
<p class="foot">Price is the flat's total price in ₹ crore (price per sqft × super area); a BHK with several variants uses its cheapest. Builder Credibility is the primary builder's score. A project with several variants of one BHK is counted once.</p>
</div>
<script>
const fig=__FIG__, PROJ=__PROJ__;
const LEVELS=['Micro market','BHK','Price','Sector','Builder','Project'];
let tr=0, cur=null;
const clean=s=>s.replace(/<br>/g,' ').replace(/<\\/?b>/g,'').replace(/\\s*\\(\\d+\\)$/,'');
function chain(id){const t=fig.data[tr],out=[];let c=id;while(c){const i=t.ids.indexOf(c);out.unshift({id:c,label:clean(t.labels[i])});c=t.parents[i];}return out;}
const narrow=()=>window.innerWidth<640;
const chartH=()=>narrow()?Math.max(300,Math.min(780,document.getElementById('chart').clientWidth+10)):780;
fig.layout.height=chartH();
Plotly.newPlot('chart',fig.data,fig.layout,{displayModeBar:false,responsive:true});
let rz; window.addEventListener('resize',()=>{clearTimeout(rz);rz=setTimeout(()=>{Plotly.relayout('chart',{height:chartH()});render();},150);});
const el=id=>document.getElementById(id);
function bar(v){return v==null?'<span class="muted">-</span>':'<div class="sc"><span>'+v+'</span><div class="bar"><i style="width:'+Math.round(v/25*100)+'%"></i></div></div>';}
function render(){
  const center=el('center'), crumb=el('crumb'), hint=el('hint'), scores=el('scores');
  if(!tr||!cur){crumb.innerHTML='<span class="cur">All micro markets</span>';hint.textContent='Click a micro market to begin.';Plotly.relayout('chart',{annotations:[]});scores.style.display='none';
    Plotly.restyle('chart',{'textfont.color':[null]},[0]);return;}
  const c=chain(cur), t=fig.data[tr], depth=c.length;
  crumb.innerHTML='<a data-all="1">All</a>'+c.map((p,k)=>'<i>&rsaquo;</i>'+(k===c.length-1?'<span class="cur">'+p.label+'</span>':'<a data-id="'+p.id.replace(/"/g,'&quot;')+'">'+p.label+'</a>')).join('');
  hint.textContent=depth<6?'Click a section to go deeper. Click the centre to go back one step.':'Click the centre to go back one step.';
  const idx=t.ids.indexOf(cur), dark=t.meta[idx]==='#ffffff';
  const fg=dark?'#ffffff':'#0f172a', muted=dark?'rgba(255,255,255,0.8)':'rgba(15,23,42,0.72)';
  if(narrow()){ // small screen: only the current step fits in the hole (the crumb above has the full path)
    const last=c[c.length-1], words=last.label.split(' '), ls=[]; let ln='';
    words.forEach(w=>{if(ln&&(ln+' '+w).length>14){ls.push(ln);ln=w;}else ln=ln?ln+' '+w:w;}); ls.push(ln);
    Plotly.relayout('chart',{annotations:[{xref:'paper',yref:'paper',x:0.5,y:0.5,xanchor:'center',yanchor:'middle',showarrow:false,align:'center',captureevents:false,
      text:'<span style="font-size:9px;color:'+muted+'">'+LEVELS[c.length-1].toUpperCase()+'</span><br><b>'+ls.slice(0,3).join('<br>')+'</b>',font:{size:12,color:fg,family:'Inter, system-ui, sans-serif'}}]});
  } else {
  // two straight columns, one row per step: labels right-aligned, values left-aligned
  const n=c.length, STEP=22, short=v=>v.length>30?v.slice(0,29)+'\u2026':v, ann=[];
  const font={size:13,family:'Inter, system-ui, sans-serif'};
  c.forEach((p,k)=>{
    const ys=((n-1)/2-k)*STEP;
    ann.push({xref:'paper',yref:'paper',x:0.5,y:0.5,xshift:-34,yshift:ys,xanchor:'right',yanchor:'middle',showarrow:false,align:'right',
      text:LEVELS[k].toUpperCase(),font:{...font,size:10,color:muted},captureevents:false});
    ann.push({xref:'paper',yref:'paper',x:0.5,y:0.5,xshift:-26,yshift:ys,xanchor:'left',yanchor:'middle',showarrow:false,align:'left',
      text:k===n-1?'<b>'+short(p.label)+'</b>':short(p.label),font:{...font,color:fg},captureevents:false});
  });
  Plotly.relayout('chart',{annotations:ann});
  }
  // hide Plotly's own centre text so only the steps show
  Plotly.restyle('chart',{'textfont.color':[t.ids.map((i,k)=>i===cur?'rgba(0,0,0,0)':t.meta[k])]},[tr]);
  // project scores table: the projects under this builder (or this one project)
  const pids=[]; const isLeaf=id=>/\\/\\d+$/.test(id)&&depth===6;
  if(depth>=5){t.ids.forEach((i,k)=>{if(t.parents[k]===cur&&/\\/\\d+$/.test(i))pids.push(i.split('/').pop());});if(depth===6)pids.push(cur.split('/').pop());}
  if(pids.length){el('scores-title').textContent=depth===6?'Project scores':'Projects of '+c[c.length-1].label;
    el('rows').innerHTML=pids.map(p=>{const j=PROJ[p];return '<tr><td class="name">'+j.name+'</td><td class="tot">'+(j.total==null?'<span class="muted">no score</span>':j.total)+'</td><td>'+bar(j.loc)+'</td><td>'+bar(j.bld)+'</td><td>'+bar(j.prod)+'</td><td>'+bar(j.inv)+'</td></tr>';}).join('');
    scores.style.display='block';}else scores.style.display='none';
}
function show(i){tr=i;cur=i?fig.data[i].ids[0]:null;Plotly.restyle('chart',{visible:fig.data.map((_,k)=>k===i)});render();}
function go(id){cur=id;Plotly.restyle('chart',{level:id},[tr]);render();}
el('crumb').addEventListener('click',e=>{const a=e.target.closest('a');if(!a)return;if(a.dataset.all){show(0);return;}go(a.dataset.id);});
let backing=false;  // the same click that goes back to the overview must not also re-open a market
el('chart').on('plotly_click',e=>{ if(backing||tr!==0)return; const i=fig.data[0].ids.indexOf(e.points[0].id); if(i>=0){show(i+1);return false;}});
el('chart').on('plotly_sunburstclick',e=>{ if(!tr)return; const root=fig.data[tr].ids[0];
  if(e.nextLevel===undefined||e.nextLevel===''||e.nextLevel===null){ if(cur===root){backing=true;setTimeout(()=>{backing=false;},80);show(0);} return; }
  cur=e.nextLevel; setTimeout(render,0);});
show(0);
</script></body></html>"""

html = (HTML.replace("__FIG__", fig.to_json()).replace("__PROJ__", json.dumps(PROJ))
        .replace("__PROJECTS__", str(df.pid.nunique())).replace("__SECTORS__", str(df.sector.nunique()))
        .replace("__MARKETS__", str(len(markets))))
open(sys.argv[1], "w").write(html)
print(totals, df.pid.nunique(), "no builder score:", sum(1 for p in PROJ.values() if p["bld"] is None))
