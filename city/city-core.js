// Shared, DOM-free city geometry: used by the page and by the tile Web Workers.
import earcut from './vendor/earcut.js';

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const lerp = (a, b, t) => a + (b - a) * t;
let O = { x: 0, y: 0, mpu: 1 };
function setOrigin(o) { O = o; }
function mercToLocal(mx, my) { return [(mx - O.x) / O.mpu, -(my - O.y) / O.mpu]; }

const BAY = 3.6, FLOOR = 3.2;
class Buf {
  constructor() { this.p = []; this.n = []; this.u = []; this.c = []; this.i = []; }
  get count() { return this.p.length / 3; }
  pack() {
    if (!this.i.length) return null;
    const nv = this.p.length / 3;
    return {
      p: new Float32Array(this.p),
      n: Int8Array.from(this.n, v => Math.round(v * 127)), // 8-bit normals save GPU memory
      u: new Float32Array(this.u),
      c: new Uint8Array(this.c),
      i: nv > 65535 ? new Uint32Array(this.i) : new Uint16Array(this.i)
    };
  }
}
function ringArea(r) { let a = 0; for (let i = 0, j = r.length - 1; i < r.length; j = i++) a += (r[j][0] * r[i][1] - r[i][0] * r[j][1]); return a / 2; }
function hexToRgb(h) { const v = parseInt(h.slice(1), 16); return [(v >> 16) & 255, (v >> 8) & 255, v & 255]; }

function addWalls(buf, ring, isHole, z0, z1, rgb, vOff = 0, vScale = FLOOR) {
  const A = ringArea(ring);
  const sgn = (isHole ? -1 : 1) * Math.sign(A || 1);
  const levels = [z0, z1];
  const ground = z0 < 0.5 ? (z1 <= 12 ? 0.6 : z1 <= 40 ? 0.72 : 0.82) : 1.0; // cheap contact darkening
  const shadeAt = z => (z <= z0 + 0.01 ? ground : 1.0);
  let L = 0;
  for (let k = 0; k < ring.length; k++) {
    const p = ring[k], q = ring[(k + 1) % ring.length];
    const dx = q[0] - p[0], dy = q[1] - p[1], len = Math.hypot(dx, dy);
    if (len < 0.05) continue;
    const nx = sgn * dy / len, ny = sgn * -dx / len;
    const u0 = L / BAY, u1 = (L + len) / BAY; L += len;
    for (let s = 0; s < levels.length - 1; s++) {
      const za = levels[s], zb = levels[s + 1], base = buf.count;
      const pts = [[p, za, u0], [q, za, u1], [q, zb, u1], [p, zb, u0]];
      for (const [pt, z, u] of pts) {
        buf.p.push(pt[0], pt[1], z); buf.n.push(nx, ny, 0); buf.u.push(u, (z - vOff) / vScale);
        const sh = shadeAt(z); buf.c.push(rgb[0] * sh, rgb[1] * sh, rgb[2] * sh);
      }
      if (sgn > 0) buf.i.push(base, base + 1, base + 2, base, base + 2, base + 3);
      else buf.i.push(base, base + 2, base + 1, base, base + 3, base + 2);
    }
  }
}
function addRoof(buf, outer, holes, z, rgb, uvScale = 1) {
  const all = outer.concat(...holes), base = buf.count;
  const flat = [], holeIdx = [];
  for (const p of outer) flat.push(p[0], p[1]);
  let hi = outer.length;
  for (const h of holes) { holeIdx.push(hi); hi += h.length; for (const p of h) flat.push(p[0], p[1]); }
  let idx;
  try { idx = earcut(flat, holeIdx.length ? holeIdx : undefined, 2); } catch (e) { return; }
  const tris = []; for (let k = 0; k < idx.length; k += 3) tris.push([idx[k], idx[k + 1], idx[k + 2]]);
  for (const p of all) { buf.p.push(p[0], p[1], z); buf.n.push(0, 0, 1); buf.u.push(p[0] * uvScale, p[1] * uvScale); buf.c.push(rgb[0], rgb[1], rgb[2]); }
  for (const [a, b, c] of tris) {
    const pa = all[a], pb = all[b], pc = all[c];
    const cr = (pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0]);
    if (cr >= 0) buf.i.push(base + a, base + b, base + c); else buf.i.push(base + a, base + c, base + b);
  }
}
// Remove duplicated closing point, tiny segments
function cleanRing(r) {
  const out = [];
  for (const p of r) { const l = out[out.length - 1]; if (!l || Math.abs(l[0] - p[0]) > 0.05 || Math.abs(l[1] - p[1]) > 0.05) out.push(p); }
  if (out.length > 1) { const a = out[0], b = out[out.length - 1]; if (Math.abs(a[0] - b[0]) < 0.05 && Math.abs(a[1] - b[1]) < 0.05) out.pop(); }
  return out;
}

const RES_TINTS = ['#f3ece0', '#efe4d2', '#f6f1ea', '#eadccb', '#f1e2cf', '#e9e4dc', '#f4e6d8', '#e6dac7', '#efe0d6', '#dfe1dc'].map(hexToRgb);
const TOWER_TINTS = ['#ffffff', '#f6f1e8', '#eef0f2', '#f3eadc', '#e9ecef'].map(hexToRgb);
const OFFICE_TINTS = ['#ffffff', '#e6eef6', '#dde8ee', '#f0f0f0'].map(hexToRgb);
const ROOF_TINTS = [
  ['#f2f1ee', 32], ['#d7d4ce', 22], ['#bf5f43', 13], ['#a4513b', 7], ['#9a9792', 12], ['#dcc9a8', 6], ['#c8cdd0', 8]
];
const ROOF_BAG = []; ROOF_TINTS.forEach(([h, w]) => { for (let i = 0; i < w; i++) ROOF_BAG.push(hexToRgb(h)); });
const IND_TINTS = ['#f1efea', '#e3e6e8', '#ece4d6', '#dfe3e6'].map(hexToRgb);
const METAL_TINTS = ['#eef1f3', '#c4d2dc', '#97aec0', '#dde1e3', '#b2bec6', '#c9b49a'].map(hexToRgb);
const darker = (c, f) => [c[0] * f, c[1] * f, c[2] * f];
const GROUND_H = 3.3;
function pointInRing(x, y, r) {
  let inside = false;
  for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
    const xi = r[i][0], yi = r[i][1], xj = r[j][0], yj = r[j][1];
    if (((yi > y) !== (yj > y)) && (x < (xj - xi) * (y - yi) / (yj - yi) + xi)) inside = !inside;
  }
  return inside;
}
// Shrink a footprint towards its centroid by roughly `d` metres (good enough for building setbacks)
function insetRing(ring, d) {
  let cx = 0, cy = 0; for (const p of ring) { cx += p[0]; cy += p[1]; } cx /= ring.length; cy /= ring.length;
  const r = Math.sqrt(Math.abs(ringArea(ring)) / Math.PI), k = Math.max(0.6, 1 - d / Math.max(r, 1));
  return ring.map(([x, y]) => [cx + (x - cx) * k, cy + (y - cy) * k]);
}
// Estimated storeys where OSM only carries the 5 m default height
function estimateHeight(area, hash) {
  if (area < 35) return hash % 2 ? 3.4 : 6.4;
  if (area < 450) return [6.9, 10.1, 10.1, 13.3, 13.3, 13.3, 16.5][hash % 7];
  if (area < 2500) return [7.2, 10.4, 13.6, 16.8][hash % 4];
  return [8, 11, 14][hash % 3];
}


// Exclusion zones clear OSM buildings where we draw our own sites. A zone is either a circle
// {x,y,r} or an oriented plot rectangle {x,y,r, c,s,hw,hd}: a building goes if its centre or
// any corner falls inside the plot (so nothing straddles the boundary wall).
function inExclusion(e, lx, ly, ring) {
  if (e.hw == null) return (lx - e.x) ** 2 + (ly - e.y) ** 2 < e.r * e.r;
  if ((lx - e.x) ** 2 + (ly - e.y) ** 2 > (e.r + 60) ** 2) return false;
  const inside = (x, y) => { const dx = x - e.x, dy = y - e.y, u = dx * e.c + dy * e.s, v = -dx * e.s + dy * e.c; return Math.abs(u) < e.hw + 0.5 && Math.abs(v) < e.hd + 0.5; };
  if (inside(lx, ly)) return true;
  for (const p of ring) if (inside(p[0], p[1])) return true;
  return false;
}
// Building geometry for one vector tile. lite = far-away tile: skip small details.
const BLD_KINDS = ['res', 'tower', 'office', 'officeB', 'ind', 'gShop', 'gStilt', 'parapet', 'roof', 'metalRoof'];
function buildTileGeometry(L, t, excl, lite) {
  const n = 2 ** t.z, ext = L.extent;
  const bufs = {}; for (const k of BLD_KINDS) bufs[k] = new Buf();
  const tanks = [];
  for (let i = 0; i < L.length; i++) {
    const f = L.feature(i), pr = f.properties;
    if (pr.underground === true || pr.underground === 'true') continue;
    const h0 = Math.max(+pr.height || 6, 3), hmin = +pr.height_min || 0;
    if (h0 - hmin < 1) continue;
    const defaultH = (+pr.height === 5 || !pr.height) && hmin === 0;
    const raw = f.loadGeometry();
    // classify rings into polygons (outer + holes) using signed area in tile space
    let polys = [], cur = null, outerSign = 0;
    for (const r of raw) {
      const a = ringArea(r.map(p => [p.x, p.y]));
      if (a === 0) continue;
      const s = Math.sign(a);
      if (!outerSign) outerSign = s;
      if (s === outerSign) { cur = { outer: r, holes: [] }; polys.push(cur); }
      else if (cur) cur.holes.push(r);
    }
    for (const poly of polys) {
      // keep polygon only in the tile that owns its centroid (avoids buffer duplicates)
      let sx = 0, sy = 0; for (const p of poly.outer) { sx += p.x; sy += p.y; }
      const ccx = sx / poly.outer.length, ccy = sy / poly.outer.length;
      if (ccx < 0 || ccy < 0 || ccx >= ext || ccy >= ext) continue;
      const toL = p => mercToLocal((t.x + p.x / ext) / n, (t.y + p.y / ext) / n);
      const outer = cleanRing(poly.outer.map(toL));
      if (outer.length < 3) continue;
      const area = Math.abs(ringArea(outer));
      if (area < 8) continue;
      const [lx, ly] = toL({ x: ccx, y: ccy });
      if (excl.some(e => inExclusion(e, lx, ly, outer))) continue;
      const holes = poly.holes.map(hr => cleanRing(hr.map(toL))).filter(r => r.length >= 3);
      const hash = (Math.imul((poly.outer[0].x + t.x * 4099) | 0, 73856093) ^ Math.imul((poly.outer[0].y + t.y * 4099) | 0, 19349663)) >>> 0;
      const h = defaultH ? estimateHeight(area, hash >>> 3) : h0;
      let kind = 'res', tints = RES_TINTS;
      if (h >= 40) { kind = hash % 3 === 0 ? 'tower' : 'office'; }
      else if (area >= 2500 && h < 20) { kind = 'ind'; }
      else if (h >= 16.6) { kind = hash % 4 === 0 ? 'office' : 'tower'; }
      // about half the glass offices get the darker blue reflective curtain wall (Cyber City look)
      if (kind === 'office' && (hash >>> 6) % 2 === 0) kind = 'officeB';
      if (kind === 'tower') tints = TOWER_TINTS; else if (kind === 'office' || kind === 'officeB') tints = OFFICE_TINTS; else if (kind === 'ind') tints = IND_TINTS;
      const rgb = tints[hash % tints.length];
      const rings = [[outer, false], ...holes.map(r => [r, true])];
      let outerTop = null;
      // walls: distinct ground storey for houses (shops / stilt parking), upper floors above it
      if (!lite && kind === 'res' && hmin < 0.5 && h >= 6.5) {
        const gb = (hash >>> 11) % 10 < 3 ? bufs.gShop : bufs.gStilt;
        for (const [r, hole] of rings) { addWalls(gb, r, hole, 0, GROUND_H, rgb, 0, GROUND_H); addWalls(bufs.res, r, hole, GROUND_H, h, rgb, GROUND_H, FLOOR); }
      } else if (!lite && (kind === 'office' || kind === 'officeB' || kind === 'tower') && h >= 28 && hmin < 0.5 && !holes.length && area > 450) {
        // high-rise: wider podium (lobby / retail floors), tower set back above it
        const podH = (kind === 'tower' ? 2 : 3) * 4.2, inset = clamp(Math.sqrt(area) * 0.09, 1.6, 4.5);
        const top = insetRing(outer, inset);
        addWalls(bufs[kind], outer, false, 0, podH, darker(rgb, 0.86), 0, 4.2);
        addWalls(bufs.parapet, outer, false, podH, podH + 1.1, [232, 232, 228], podH, 1.1);
        addRoof(bufs.roof, outer, [top], podH, [196, 194, 190], 1 / 22);
        addWalls(bufs[kind], top, false, podH, h, rgb, podH, FLOOR);
        outerTop = top;
      } else {
        const vs = kind === 'ind' ? 4.6 : FLOOR;
        for (const [r, hole] of rings) addWalls(bufs[kind], r, hole, hmin, h, rgb, hmin, vs);
      }
      const roofRing = outerTop || outer;
      // parapet around the roof edge
      const pH = kind === 'res' ? 1.0 : kind === 'ind' ? 0.8 : kind === 'office' || kind === 'officeB' ? 1.4 : 1.2;
      const pc = kind === 'res' ? rgb : [236, 236, 233];
      if (!lite) for (const [r] of (outerTop ? [[outerTop]] : rings)) addWalls(bufs.parapet, r, false, h, h + pH, pc, h, pH);
      // roof
      if (kind === 'ind') addRoof(bufs.metalRoof, outer, holes, h, METAL_TINTS[(hash >>> 7) % METAL_TINTS.length], 1 / 20);
      else addRoof(bufs.roof, roofRing, outerTop ? [] : holes, h, ROOF_BAG[(hash >>> 7) % ROOF_BAG.length], 1 / 22);
      // rooftop plant on taller buildings: lift machine room + AC / cooling units
      if (!lite && h >= 16 && kind !== 'res' && kind !== 'ind') {
        let mx = 0, my = 0; for (const p of roofRing) { mx += p[0]; my += p[1]; } mx /= roofRing.length; my /= roofRing.length;
        const side = Math.sqrt(Math.abs(ringArea(roofRing)));
        const units = [[0, 0, side * 0.16, side * 0.11, h >= 40 ? 4 : 3]];
        for (let k = 0; k < 2 + (hash >>> 4) % 3; k++) {
          const a = ((hash >>> (k * 3)) % 628) / 100, d = side * (0.18 + 0.05 * k);
          units.push([Math.cos(a) * d, Math.sin(a) * d, 1.4 + k * 0.3, 1.1, 1.6]);
        }
        for (const [ox, oy, hx, hy, uh] of units) {
          const sq = [[-hx, -hy], [hx, -hy], [hx, hy], [-hx, hy]].map(([a, b]) => [mx + ox + a, my + oy + b]);
          if (!sq.every(p => pointInRing(p[0], p[1], roofRing))) continue;
          addWalls(bufs.parapet, sq, false, h, h + uh, [212, 214, 216], h, uh);
          addRoof(bufs.metalRoof, sq, [], h + uh, [190, 196, 200], 1 / 20);
        }
      }
      // rooftop stair room (mumty) + black water tanks on houses
      if (!lite && kind === 'res' && area > 60 && h >= 6.5) {
        let mx = 0, my = 0; for (const p of outer) { mx += p[0]; my += p[1]; } mx /= outer.length; my /= outer.length;
        let best = 0, ang = 0;
        for (let k = 0; k < outer.length; k++) { const a = outer[k], b = outer[(k + 1) % outer.length], l = Math.hypot(b[0] - a[0], b[1] - a[1]); if (l > best) { best = l; ang = Math.atan2(b[1] - a[1], b[0] - a[0]); } }
        const ca = Math.cos(ang), sa = Math.sin(ang), side = 2.7, off = ((hash >>> 5) % 3 - 1) * 2.5;
        const cx = mx + ca * off, cy = my + sa * off;
        const sq = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => [cx + (a * ca - b * sa) * side / 2, cy + (a * sa + b * ca) * side / 2]);
        if (sq.every(p => pointInRing(p[0], p[1], outer))) {
          const mh = 2.6;
          addWalls(bufs.res, sq, false, h, h + mh, darker(rgb, 0.97), h, FLOOR);
          addRoof(bufs.roof, sq, [], h + mh, ROOF_BAG[(hash >>> 9) % ROOF_BAG.length], 1 / 22);
          const nT = 1 + ((hash >>> 13) % 2);
          for (let k = 0; k < nT; k++) { const o = (k - (nT - 1) / 2) * 1.35; tanks.push([cx + ca * o, cy + sa * o, h + mh]); }
        } else if (pointInRing(mx, my, outer)) tanks.push([mx, my, h]);
      }
    }
  }
  const meshes = {}; for (const k of BLD_KINDS) { const pk = bufs[k].pack(); if (pk) meshes[k] = pk; }
  return { meshes, tanks: new Float32Array(tanks.flat()) };
}

const ROAD_CFG = {
  motorway:  { speed: 17, lanes: [3.6, 7.2, 10.6], w: 3.2 },
  trunk:     { speed: 14, lanes: [3.4, 6.8], w: 2.8 },
  primary:   { speed: 12, lanes: [3.2, 6.4], w: 2.2 },
  secondary: { speed: 10, lanes: [2.9, 5.6], w: 1.6 },
  tertiary:  { speed: 8,  lanes: [2.5], w: 1.0 },
  minor:     { speed: 5.5,  lanes: [1.9], w: 0.22 }
};
const MAJOR = new Set(['motorway', 'trunk', 'primary', 'secondary']);
function extractRoads(L, t) {
  if (!L) return [];
  const n = 2 ** t.z, ext = L.extent, out = [];
  for (let i = 0; i < L.length; i++) {
    const f = L.feature(i), pr = f.properties, cfg = ROAD_CFG[pr.class];
    if (!cfg || f.type !== 2 || pr.brunnel === 'tunnel') continue;
    const oneway = +pr.oneway || 0;
    for (const line of f.loadGeometry()) {
      const pts = [];
      for (const p of line) {
        const q = mercToLocal((t.x + p.x / ext) / n, (t.y + p.y / ext) / n), l = pts[pts.length - 1];
        if (!l || Math.hypot(q[0] - l[0], q[1] - l[1]) > 0.3) pts.push(q);
      }
      if (pts.length < 2) continue;
      const cum = [0];
      for (let k = 1; k < pts.length; k++) cum.push(cum[k - 1] + Math.hypot(pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1]));
      const len = cum[cum.length - 1];
      if (len < 12) continue;
      const mid = pts[Math.floor(pts.length / 2)];
      out.push({ pts, cum, len, cls: pr.class, cfg, oneway, cx: mid[0], cy: mid[1], dead: false });
    }
  }
  return out;
}

// ---------- land parcels (OSM landuse polygons) for fitting project / school plots ----------
// Each outer ring piece in local metres, with `core` flags marking vertices inside the tile proper
// (edges between two out-of-tile vertices are just the tile clip line, not a real boundary).
const PARCEL_LAYERS = ['residential', 'construction', 'commercial', 'education'];
function extractParcels(vt, t) {
  const out = [], n = 2 ** t.z;
  for (const name of PARCEL_LAYERS) {
    const L = vt.layers[name]; if (!L) continue;
    const ext = L.extent;
    for (let i = 0; i < L.length; i++) {
      const f = L.feature(i); if (f.type !== 3) continue;
      let outerSign = 0;
      for (const ring of f.loadGeometry()) {
        const sa = ringArea(ring.map(p => [p.x, p.y])); if (!sa) continue;
        if (!outerSign) outerSign = Math.sign(sa);
        if (Math.sign(sa) !== outerSign || ring.length < 4) continue; // skip holes
        const pts = ring.map(p => mercToLocal((t.x + p.x / ext) / n, (t.y + p.y / ext) / n));
        const area = Math.abs(ringArea(pts)); if (area < 1500) continue;
        out.push({ cls: name, area, pts, core: ring.map(p => p.x >= 0 && p.x <= ext && p.y >= 0 && p.y <= ext) });
      }
    }
  }
  return out;
}

// ---------- 3D road surfaces (asphalt, markings, kerbs, medians, footpaths) ----------
const ROAD_Z = 0.1;
function roadHalf(r) {
  const L = r.cfg.lanes, margin = r.cls === 'minor' ? 1.5 : 1.9;
  return r.oneway ? (L[L.length - 1] - L[0]) / 2 + margin : L[L.length - 1] + margin;
}
// s-ranges of a polyline that lie inside an axis-aligned box (Liang–Barsky per segment)
function insideRanges(r, x0, y0, x1, y1) {
  const out = [];
  for (let k = 0; k < r.pts.length - 1; k++) {
    const p = r.pts[k], q = r.pts[k + 1], dx = q[0] - p[0], dy = q[1] - p[1];
    let t0 = 0, t1 = 1, ok = true;
    for (const [pp, qq] of [[-dx, p[0] - x0], [dx, x1 - p[0]], [-dy, p[1] - y0], [dy, y1 - p[1]]]) {
      if (pp === 0) { if (qq < 0) { ok = false; break; } continue; }
      const t = qq / pp;
      if (pp < 0) t0 = Math.max(t0, t); else t1 = Math.min(t1, t);
      if (t0 > t1) { ok = false; break; }
    }
    if (!ok) continue;
    const sl = r.cum[k + 1] - r.cum[k], a = r.cum[k] + t0 * sl, b = r.cum[k] + t1 * sl, l = out[out.length - 1];
    if (l && a - l[1] < 0.01) l[1] = b; else out.push([a, b]);
  }
  return out;
}
// ranges minus gaps (each gap = [centre, radius])
function cutGaps(ranges, gaps, minLen = 0.8) {
  let cur = ranges;
  for (const [c, g] of gaps) {
    const next = [];
    for (const [a, b] of cur) {
      if (c + g <= a || c - g >= b) { next.push([a, b]); continue; }
      if (c - g - a > minLen) next.push([a, c - g]);
      if (b - (c + g) > minLen) next.push([c + g, b]);
    }
    cur = next;
  }
  return cur;
}
// points along r between s=a..b with left normals (mitred at vertices)
function sampleRoad(r, a, b) {
  const P = r.pts, C = r.cum, out = [];
  const segN = k => { const dx = P[k + 1][0] - P[k][0], dy = P[k + 1][1] - P[k][1], l = Math.hypot(dx, dy) || 1; return [-dy / l, dx / l]; };
  const at = s => { let k = 0; while (k < P.length - 2 && C[k + 1] < s) k++; const f = clamp((s - C[k]) / ((C[k + 1] - C[k]) || 1), 0, 1), n = segN(k); return { x: lerp(P[k][0], P[k + 1][0], f), y: lerp(P[k][1], P[k + 1][1], f), nx: n[0], ny: n[1], s }; };
  out.push(at(a));
  for (let k = 1; k < P.length - 1; k++) {
    if (C[k] <= a + 0.05 || C[k] >= b - 0.05) continue;
    const n0 = segN(k - 1), n1 = segN(k); let nx = n0[0] + n1[0], ny = n0[1] + n1[1]; const l = Math.hypot(nx, ny) || 1; nx /= l; ny /= l;
    const m = 1 / Math.max(nx * n0[0] + ny * n0[1], 0.55);
    out.push({ x: P[k][0], y: P[k][1], nx: nx * m, ny: ny * m, s: C[k] });
  }
  out.push(at(b));
  return out;
}
// flat strip across lateral columns `offs` (left positive); uv(s, off) -> [u, v]
function addStrip(buf, smp, offs, z, cols, uv) {
  const base = buf.count, nc = offs.length;
  for (const p of smp) for (let j = 0; j < nc; j++) {
    const o = offs[j]; buf.p.push(p.x + p.nx * o, p.y + p.ny * o, z); buf.n.push(0, 0, 1);
    const t = uv(p.s, o); buf.u.push(t[0], t[1]); const c = cols ? cols[j] : [255, 255, 255]; buf.c.push(c[0], c[1], c[2]);
  }
  for (let i = 0; i < smp.length - 1; i++) for (let j = 0; j < nc - 1; j++) {
    const a = base + i * nc + j, b = a + nc; buf.i.push(a, b, b + 1, a, b + 1, a + 1);
  }
}
// raised median / divider box between lateral offsets o0..o1
function addMedian(side, top, smp, o0, o1, h) {
  addStrip(top, smp, [o0, o1], ROAD_Z + h, [[235, 235, 235], [235, 235, 235]], (s, o) => [s / 6, o / 6]);
  for (const [o, sg] of [[o0, -1], [o1, 1]]) {
    const base = side.count;
    for (const p of smp) for (const z of [0, ROAD_Z + h]) {
      side.p.push(p.x + p.nx * o, p.y + p.ny * o, z); const l = Math.hypot(p.nx, p.ny) || 1; side.n.push(sg * p.nx / l, sg * p.ny / l, 0);
      side.u.push(p.s / 2, z / (ROAD_Z + h)); side.c.push(255, 255, 255);
    }
    for (let i = 0; i < smp.length - 1; i++) { const a = base + i * 2; side.i.push(a, a + 2, a + 3, a, a + 3, a + 1); }
  }
  // end caps
  for (const p of [smp[0], smp[smp.length - 1]]) {
    const base = side.count;
    for (const [o, z] of [[o0, 0], [o1, 0], [o1, ROAD_Z + h], [o0, ROAD_Z + h]]) { side.p.push(p.x + p.nx * o, p.y + p.ny * o, z); side.n.push(0, 0, 1); side.u.push(o / 2, z); side.c.push(255, 255, 255); }
    side.i.push(base, base + 1, base + 2, base, base + 2, base + 3);
  }
}
const ROAD_KINDS = ['asphalt', 'footpath', 'kerbPaint', 'markWhite', 'markDash', 'markYellow', 'zebra', 'medianSide', 'medianTop', 'metro'];

// ---------- elevated metro viaduct (OSM subway lines tagged overground) ----------
const DECK_Z0 = 9.2, DECK_Z1 = 10.9, DECK_HW = 4.4, PIER_EVERY = 28;
function addBoxRot(buf, cx, cy, ang, hl, hw, z0, z1, rgb) {
  const ca = Math.cos(ang), sa = Math.sin(ang);
  const ring = [[-hl, -hw], [hl, -hw], [hl, hw], [-hl, hw]].map(([a, b]) => [cx + a * ca - b * sa, cy + a * sa + b * ca]);
  addWalls(buf, ring, false, z0, z1, rgb, z0, 3.2);
  addRoof(buf, ring, [], z1, rgb, 1);
}
function addDeck(buf, smp, hw, z0, z1, rgb, under) {
  addStrip(buf, smp, [-hw, hw], z1, [rgb, rgb], (s, o) => [s / 8, o / 8]);                 // top
  const base0 = buf.count;                                                                    // underside, facing down
  for (const p of smp) for (const o of [-hw, hw]) { buf.p.push(p.x + p.nx * o, p.y + p.ny * o, z0); buf.n.push(0, 0, -1); buf.u.push(p.s / 8, o / 8); buf.c.push(under[0], under[1], under[2]); }
  for (let i = 0; i < smp.length - 1; i++) { const a = base0 + i * 2; buf.i.push(a, a + 3, a + 2, a, a + 1, a + 3); }
  for (const [o, sg] of [[-hw, -1], [hw, 1]]) {                                               // side girders (parapet lip above deck)
    const base = buf.count;
    for (const p of smp) for (const z of [z0, z1 + 0.9]) {
      const l = Math.hypot(p.nx, p.ny) || 1;
      buf.p.push(p.x + p.nx * o, p.y + p.ny * o, z); buf.n.push(sg * p.nx / l, sg * p.ny / l, 0); buf.u.push(p.s / 8, z / 2);
      const sh = z <= z0 + 0.01 ? 0.78 : 1; buf.c.push(rgb[0] * sh, rgb[1] * sh, rgb[2] * sh);
    }
    for (let i = 0; i < smp.length - 1; i++) { const a = base + i * 2; if (sg > 0) buf.i.push(a, a + 3, a + 2, a, a + 1, a + 3); else buf.i.push(a, a + 2, a + 3, a, a + 3, a + 1); }
  }
}
function buildMetroGeometry(L, t) {
  if (!L) return null;
  const n = 2 ** t.z, ext = L.extent, [ax, ay] = mercToLocal(t.x / n, t.y / n), [bx, by] = mercToLocal((t.x + 1) / n, (t.y + 1) / n);
  const X0 = Math.min(ax, bx), X1 = Math.max(ax, bx), Y0 = Math.min(ay, by), Y1 = Math.max(ay, by);
  const buf = new Buf(), CON = [222, 214, 202], UNDER = [150, 146, 140];
  for (let i = 0; i < L.length; i++) {
    const f = L.feature(i), pr = f.properties;
    if (f.type !== 2 || !(pr.overground === true || pr.overground === 'true') || pr.brunnel === 'tunnel') continue;
    for (const line of f.loadGeometry()) {
      const pts = [];
      for (const p of line) { const q = mercToLocal((t.x + p.x / ext) / n, (t.y + p.y / ext) / n), l = pts[pts.length - 1]; if (!l || Math.hypot(q[0] - l[0], q[1] - l[1]) > 0.5) pts.push(q); }
      if (pts.length < 2) continue;
      const cum = [0]; for (let k = 1; k < pts.length; k++) cum.push(cum[k - 1] + Math.hypot(pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1]));
      const r = { pts, cum };
      for (const [a, b] of insideRanges(r, X0, Y0, X1, Y1)) {
        if (b - a < 1) continue;
        addDeck(buf, sampleRoad(r, a, b), DECK_HW, DECK_Z0, DECK_Z1, CON, UNDER);
        for (let s = Math.ceil(a / PIER_EVERY) * PIER_EVERY; s <= b; s += PIER_EVERY) {
          const [p] = sampleRoad(r, s, Math.min(s + 1, b)), ang = Math.atan2(p.ny, p.nx);
          addBoxRot(buf, p.x, p.y, ang, 0.9, 0.9, 0, DECK_Z0 - 1.3, CON);            // pier
          addBoxRot(buf, p.x, p.y, ang, DECK_HW - 0.4, 1.1, DECK_Z0 - 1.3, DECK_Z0, CON); // pier cap
        }
      }
    }
  }
  const pk = buf.pack();
  return pk;
}
// Avenue trees along big roads: [x, y, scale, variant] per tree
const TREE_ROADS = new Set(['motorway', 'trunk', 'primary', 'secondary']);
function roadTrees(roads, t) {
  if (!roads || !roads.length) return new Float32Array(0);
  const n = 2 ** t.z, [ax, ay] = mercToLocal(t.x / n, t.y / n), [bx, by] = mercToLocal((t.x + 1) / n, (t.y + 1) / n);
  const X0 = Math.min(ax, bx), X1 = Math.max(ax, bx), Y0 = Math.min(ay, by), Y1 = Math.max(ay, by);
  const out = [], SP = 15;
  for (const r of roads) {
    if (!TREE_ROADS.has(r.cls) || r.len < 40) continue;
    const h = r.half ?? roadHalf(r), sides = r.oneway ? [1] : [1, -1];
    for (const [a, b] of insideRanges(r, X0, Y0, X1, Y1)) {
      for (let s = Math.ceil(a / SP) * SP + 6; s < b - 6; s += SP) {
        const [p] = sampleRoad(r, s, Math.min(s + 1, b)), l = Math.hypot(p.nx, p.ny) || 1;
        for (const sg of sides) {
          const hsh = Math.imul((s * 13 + sg * 7 + r.cx) | 0, 2654435761) >>> 0;
          if (hsh % 7 === 0) continue; // natural gaps
          const o = sg * (h + 1.9);
          out.push(p.x + p.nx / l * o, p.y + p.ny / l * o, 0.8 + (hsh % 100) / 220, (hsh >>> 8) % 3 === 0 ? 1 : 0);
        }
      }
    }
  }
  return new Float32Array(out);
}
function buildRoadGeometry(roads, t, lights = []) {
  if (!roads || !roads.length) return null;
  const n = 2 ** t.z, [ax, ay] = mercToLocal(t.x / n, t.y / n), [bx, by] = mercToLocal((t.x + 1) / n, (t.y + 1) / n);
  const X0 = Math.min(ax, bx), X1 = Math.max(ax, bx), Y0 = Math.min(ay, by), Y1 = Math.max(ay, by);
  // junctions: vertices where >= 3 road arms meet
  const arms = new Map(), key = p => p[0].toFixed(1) + ',' + p[1].toFixed(1);
  for (const r of roads) {
    r.half = roadHalf(r);
    r.pts.forEach((p, k) => { const kk = key(p); let a = arms.get(kk); if (!a) arms.set(kk, a = { n: 0, h: 0, major: false }); a.n += (k === 0 || k === r.pts.length - 1) ? 1 : 2; a.h = Math.max(a.h, r.half); if (MAJOR.has(r.cls) || r.cls === 'tertiary') a.major = true; });
  }
  const B = { asphalt: new Buf(), footpath: new Buf(), kerbPaint: new Buf(), markWhite: new Buf(), markDash: new Buf(), markYellow: new Buf(), zebra: new Buf(), medianSide: new Buf(), medianTop: new Buf() };
  const DUST = [226, 212, 188], TAR = [214, 214, 214], TAR_MINOR = [228, 224, 216];
  const PAVE_IN = [240, 240, 240], PAVE_OUT = [214, 202, 184];
  for (const r of roads) {
    const inside = insideRanges(r, X0, Y0, X1, Y1);
    if (!inside.length) continue;
    const h = r.half, major = MAJOR.has(r.cls), big = major || r.cls === 'tertiary', minor = r.cls === 'minor';
    const junc = [];
    r.pts.forEach((p, k) => { const a = arms.get(key(p)); if (a && a.n >= 3) junc.push({ s: r.cum[k], h: a.h, major: a.major }); });
    // 1) asphalt carriageway, dusty edges
    const asp = cutGaps(inside, []);
    const edge = Math.min(minor ? 1.4 : 1.0, h * 0.35);
    for (const [a, b] of asp) addStrip(B.asphalt, sampleRoad(r, a, b), [-h, -h + edge, h - edge, h], ROAD_Z, [DUST, minor ? TAR_MINOR : TAR, minor ? TAR_MINOR : TAR, DUST], (s, o) => [s / 16, o / 16]);
    if (minor) continue;
    // 2) markings, kerbs, medians and footpaths stop at junctions
    const mk = cutGaps(inside, junc.map(j => [j.s, j.h + 1.2]));
    const fp = cutGaps(inside, junc.map(j => [j.s, j.h + 3.4]));
    const L = r.cfg.lanes;
    for (const [a, b] of mk) {
      const smp = sampleRoad(r, a, b);
      const line = (buf, o, w, len = 1) => addStrip(buf, smp, [o - w / 2, o + w / 2], ROAD_Z, null, (s) => [s / len, 0]);
      if (r.oneway) {
        const c = (L[L.length - 1] + L[0]) / 2;
        for (let i = 0; i < L.length - 1; i++) line(B.markDash, (L[i] + L[i + 1]) / 2 - c, 0.15, 7.5);
        line(B.markWhite, h - 0.45, 0.15);        // left (kerb-side) edge line
        line(B.markYellow, -h + 0.45, 0.15);      // median-side edge line
        if (major) addStrip(B.kerbPaint, smp, [-h - 0.35, -h], ROAD_Z, null, s => [s / 2, 0]);
      } else if (major) {
        addMedian(B.medianSide, B.medianTop, smp, -0.6, 0.6, 0.38); // painted concrete divider
        for (let i = 0; i < L.length - 1; i++) for (const sg of [1, -1]) line(B.markDash, sg * (L[i] + L[i + 1]) / 2, 0.15, 7.5);
        for (const sg of [1, -1]) line(B.markWhite, sg * (h - 0.45), 0.15);
      } else { // tertiary: broken centre line
        line(B.markDash, 0, 0.15, 6);
        for (const sg of [1, -1]) line(B.markWhite, sg * (h - 0.35), 0.12);
      }
    }
    // street lights (stop short of junctions): double-arm poles on the median of divided roads,
    // single-arm poles on the median side of one-way carriageways, alternating kerb poles elsewhere.
    // Output per pole: [x, y, arm angle, kind 0 single | 1 double]
    if (big) {
      const SP = major ? 32 : 30;
      for (const [a, b] of fp) for (let s = Math.ceil(a / SP) * SP + SP / 2; s < b - 2; s += SP) {
        const [p] = sampleRoad(r, s, Math.min(s + 1, b)), l = Math.hypot(p.nx, p.ny) || 1, nx = p.nx / l, ny = p.ny / l, na = Math.atan2(ny, nx);
        if (!r.oneway && major) lights.push(p.x, p.y, na, 1);
        else if (r.oneway) { const o = -h - 0.45; lights.push(p.x + nx * o, p.y + ny * o, na, 0); }
        else { const sg = Math.round(s / SP) % 2 ? 1 : -1, o = sg * (h + 0.7); lights.push(p.x + nx * o, p.y + ny * o, sg > 0 ? na + Math.PI : na, 0); }
      }
    }
    // kerb paint + footpath along the outer edge(s)
    if (big) for (const [a, b] of fp) {
      const smp = sampleRoad(r, a, b), sides = r.oneway ? [1] : [1, -1];
      for (const sg of sides) {
        const o0 = sg * h, o1 = sg * (h + 0.3), o2 = sg * (h + 2.6);
        addStrip(B.kerbPaint, smp, sg > 0 ? [o0, o1] : [o1, o0], ROAD_Z, null, s => [s / 2, 0]);
        addStrip(B.footpath, smp, sg > 0 ? [o1, o2] : [o2, o1], ROAD_Z, sg > 0 ? [PAVE_IN, PAVE_OUT] : [PAVE_OUT, PAVE_IN], (s, o) => [s / 4, o / 4]);
      }
    }
    // zebra crossings just before major junctions
    for (const j of junc) {
      if (!j.major || !big) continue;
      for (const sg of [-1, 1]) {
        const a = j.s + sg * (j.h + 1.6), b = a + sg * 3.2, lo = Math.min(a, b), hi = Math.max(a, b);
        if (!inside.some(([x, y]) => lo >= x && hi <= y)) continue;
        addStrip(B.zebra, sampleRoad(r, lo, hi), [-h + 0.4, h - 0.4], ROAD_Z, null, (s, o) => [o / 1.0, 0]);
      }
    }
  }
  const out = {}; for (const k in B) { const pk = B[k].pack(); if (pk) out[k] = pk; }
  return out;
}


// Whole tile job: decode the MVT, then build buildings (+ roads the first time).
function processTile(job, VectorTile, Pbf) {
  setOrigin(job.origin);
  const vt = new VectorTile(new Pbf(new Uint8Array(job.buf)));
  const t = { z: job.z, x: job.x, y: job.y };
  if (job.roadsOnly) { // just the road centre-lines, for fitting project plots between roads
    const roads = extractRoads(vt.layers.road, t);
    for (const r of roads) r.half = roadHalf(r);
    return { key: job.key, seq: job.seq, roadsOnly: true, roads, parcels: extractParcels(vt, t) };
  }
  const out = { key: job.key, seq: job.seq, lite: job.lite };
  if (job.wantRoads) {
    out.roads = extractRoads(vt.layers.road, t);
    const lights = [];
    out.road = buildRoadGeometry(out.roads, t, lights);
    out.lights = new Float32Array(lights);
    const metro = buildMetroGeometry(vt.layers.subway, t);
    if (metro) { out.road = out.road || {}; out.road.metro = metro; }
    out.trees = roadTrees(out.roads, t);
    out.parcels = extractParcels(vt, t);
  }
  const L = vt.layers.building;
  out.bld = L ? buildTileGeometry(L, t, job.excl, job.lite) : null;
  return out;
}
function transferables(out) {
  const list = [];
  const add = g => { if (g) for (const k in g) { const pk = g[k]; for (const a in pk) list.push(pk[a].buffer); } };
  if (out.bld) { add(out.bld.meshes); list.push(out.bld.tanks.buffer); }
  add(out.road);
  if (out.trees) list.push(out.trees.buffer);
  if (out.lights) list.push(out.lights.buffer);
  return list;
}

export {
  setOrigin, BAY, FLOOR, GROUND_H, Buf, ringArea, hexToRgb, addWalls, addRoof, cleanRing, pointInRing, estimateHeight,
  ROAD_CFG, MAJOR, ROAD_Z, BLD_KINDS, ROAD_KINDS, extractRoads, buildTileGeometry, buildRoadGeometry, processTile, transferables
};
