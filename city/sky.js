/* Sun and moon for the city view: where they are for a date and time over Gurugram, the moon's phase,
 * a sky dial, and discs drawn in the sky when the camera can see them.
 * Positions use the standard low-precision astronomical formulas (as popularised by SunCalc),
 * good to about a degree; no network calls. Azimuths are degrees clockwise from north. */
(function (root) {
  const RAD = Math.PI / 180, OBLIQUITY = RAD * 23.4397, IST_HOURS = 5.5;
  const LAT = 28.44, LNG = 77.06;

  const days = date => date.valueOf() / 86400000 - 0.5 + 2440588 - 2451545;
  const equatorial = (l, b) => ({
    ra: Math.atan2(Math.sin(l) * Math.cos(OBLIQUITY) - Math.tan(b) * Math.sin(OBLIQUITY), Math.cos(l)),
    dec: Math.asin(Math.sin(b) * Math.cos(OBLIQUITY) + Math.cos(b) * Math.sin(OBLIQUITY) * Math.sin(l)),
  });
  function sunCoords(d) {
    const M = RAD * (357.5291 + 0.98560028 * d);
    const C = RAD * (1.9148 * Math.sin(M) + 0.02 * Math.sin(2 * M) + 0.0003 * Math.sin(3 * M));
    return equatorial(M + C + RAD * 102.9372 + Math.PI, 0);
  }
  function moonCoords(d) {
    const L = RAD * (218.316 + 13.176396 * d), M = RAD * (134.963 + 13.064993 * d), F = RAD * (93.272 + 13.22935 * d);
    return { ...equatorial(L + RAD * 6.289 * Math.sin(M), RAD * 5.128 * Math.sin(F)), dist: 385001 - 20905 * Math.cos(M) };
  }
  function horizontal(d, { ra, dec }) {
    const H = RAD * (280.16 + 360.9856235 * d) + RAD * LNG - ra, phi = RAD * LAT;
    const el = Math.asin(Math.sin(phi) * Math.sin(dec) + Math.cos(phi) * Math.cos(dec) * Math.cos(H));
    const az = Math.atan2(Math.sin(H), Math.cos(H) * Math.sin(phi) - Math.tan(dec) * Math.cos(phi));
    return { el: el / RAD, az: (az / RAD + 180 + 360) % 360 };
  }

  // day = 'YYYY-MM-DD' and hour = 0..24, both in Indian time, whatever the viewer's own time zone is.
  function istDate(day, hour) {
    const [y, m, d] = day.split('-').map(Number);
    return new Date(Date.UTC(y, m - 1, d) + (hour - IST_HOURS) * 3600000);
  }
  function istNow(now = new Date()) {
    const t = new Date(now.valueOf() + IST_HOURS * 3600000);
    return { day: t.toISOString().slice(0, 10), hour: t.getUTCHours() + t.getUTCMinutes() / 60 };
  }
  const sun = date => horizontal(days(date), sunCoords(days(date)));
  function moon(date) {
    const d = days(date), p = horizontal(d, moonCoords(d));
    p.el -= 0.95 * Math.cos(p.el * RAD); // the moon is close: seen from the ground it sits about 1° lower
    return p;
  }
  function phase(date) {
    const d = days(date), s = sunCoords(d), m = moonCoords(d), sunKm = 149598000;
    const phi = Math.acos(Math.sin(s.dec) * Math.sin(m.dec) + Math.cos(s.dec) * Math.cos(m.dec) * Math.cos(s.ra - m.ra));
    const inc = Math.atan2(sunKm * Math.sin(phi), m.dist - sunKm * Math.cos(phi));
    const angle = Math.atan2(Math.cos(s.dec) * Math.sin(s.ra - m.ra),
      Math.sin(s.dec) * Math.cos(m.dec) - Math.cos(s.dec) * Math.sin(m.dec) * Math.cos(s.ra - m.ra));
    const lit = (1 + Math.cos(inc)) / 2, cycle = 0.5 + 0.5 * inc * (angle < 0 ? -1 : 1) / Math.PI;
    const waxing = cycle < 0.5;
    const name = lit < 0.03 ? 'New moon' : lit > 0.97 ? 'Full moon'
      : Math.abs(lit - 0.5) < 0.07 ? (waxing ? 'First quarter' : 'Last quarter')
      : `${waxing ? 'Waxing' : 'Waning'} ${lit < 0.5 ? 'crescent' : 'gibbous'}`;
    return { lit, waxing, name };
  }

  // A day's track (every 10 minutes) and when the body rises and sets (nearest 2 minutes).
  const dayCache = new Map();
  function dayInfo(day) {
    if (dayCache.has(day)) return dayCache.get(day);
    const info = { sunTrack: [], moonTrack: [], sunrise: null, sunset: null };
    let before = sun(istDate(day, 0)).el;
    for (let i = 1; i <= 720; i++) {
      const hour = i / 30, date = istDate(day, hour), s = sun(date);
      if (before < -0.833 && s.el >= -0.833) info.sunrise = hour;
      if (before >= -0.833 && s.el < -0.833) info.sunset = hour;
      before = s.el;
      if (i % 5 === 0) { info.sunTrack.push(s); info.moonTrack.push(moon(date)); }
    }
    dayCache.set(day, info);
    return info;
  }

  // Lit part of the moon as an SVG path (northern hemisphere: a waxing moon is lit on the right).
  function moonPath(cx, cy, r, lit, waxing) {
    const rx = Math.abs(1 - 2 * lit) * r, side = waxing ? 1 : 0;
    const back = lit > 0.5 ? side : 1 - side;
    return `M ${cx} ${cy - r} A ${r} ${r} 0 0 ${side} ${cx} ${cy + r} A ${rx} ${r} 0 0 ${back} ${cx} ${cy - r} Z`;
  }
  const moonSvg = (cx, cy, r, p) =>
    `<circle cx="${cx}" cy="${cy}" r="${r}" fill="#2b3350" stroke="#8b95b5" stroke-width="0.6"/><path d="${moonPath(cx, cy, r, p.lit, p.waxing)}" fill="#eef2ff"/>`;

  // The dial is the sky seen from above: rim = horizon, centre = straight overhead; turns with the map.
  function dialSvg(state, bearing) {
    const C = 75, R = 62;
    const at = p => {
      const r = R * (1 - Math.max(p.el, 0) / 90), a = (p.az - bearing) * RAD;
      return [C + r * Math.sin(a), C - r * Math.cos(a)];
    };
    const track = (points, colour) => {
      let out = '', pen = false;
      for (const p of points) {
        if (p.el < 0) { pen = false; continue; }
        const [x, y] = at(p);
        out += `${pen ? 'L' : 'M'} ${x.toFixed(1)} ${y.toFixed(1)} `;
        pen = true;
      }
      return `<path d="${out}" fill="none" stroke="${colour}" stroke-width="1.2" stroke-dasharray="3 3"/>`;
    };
    let svg = `<circle cx="${C}" cy="${C}" r="${R}" fill="rgba(255,255,255,.05)" stroke="rgba(255,255,255,.25)"/>`;
    ['N', 'E', 'S', 'W'].forEach((n, i) => {
      const a = (i * 90 - bearing) * RAD;
      svg += `<text x="${C + (R + 8) * Math.sin(a)}" y="${C - (R + 8) * Math.cos(a) + 3.5}" text-anchor="middle" font-size="10" fill="#aab3c5">${n}</text>`;
    });
    svg += track(state.info.sunTrack, '#f5c451') + track(state.info.moonTrack, '#8fa6e8');
    if (state.moon.el > 0) svg += moonSvg(...at(state.moon), 6, state.phase);
    if (state.sun.el > 0) { const [x, y] = at(state.sun); svg += `<circle cx="${x}" cy="${y}" r="6.5" fill="#ffd166" stroke="#fff3c4" stroke-width="1.5"/>`; }
    return svg;
  }

  // Where a direction in the sky lands on screen for the current camera, or null when it is out of view.
  function onScreen(map, p) {
    if (p.el <= 0) return null;
    const box = map.getContainer(), W = box.clientWidth, H = box.clientHeight;
    const b = map.getBearing() * RAD, t = map.getPitch() * RAD, az = p.az * RAD, el = p.el * RAD;
    const d = [Math.sin(az) * Math.cos(el), Math.cos(az) * Math.cos(el), Math.sin(el)];
    const dot = v => d[0] * v[0] + d[1] * v[1] + d[2] * v[2];
    const depth = dot([Math.sin(b) * Math.sin(t), Math.cos(b) * Math.sin(t), -Math.cos(t)]);
    if (depth <= 0) return null;
    const fov = (map.transform && map.transform.fov ? map.transform.fov : 36.87) * RAD;
    const focal = H / 2 / Math.tan(fov / 2);
    const x = W / 2 + focal * dot([Math.cos(b), -Math.sin(b), 0]) / depth;
    const y = H / 2 - focal * dot([Math.sin(b) * Math.cos(t), Math.cos(b) * Math.cos(t), Math.sin(t)]) / depth;
    return x > -30 && x < W + 30 && y > -30 && y < H + 30 ? { x, y } : null;
  }

  // Draws the dial and the sky discs, and keeps them in step with the camera.
  let current = null;
  function redraw(map) {
    if (!current) return;
    const dial = document.getElementById('skyDial');
    if (dial) dial.innerHTML = dialSvg(current, map.getBearing());
    for (const [id, body] of [['skySun', current.sun], ['skyMoon', current.moon]]) {
      const el = document.getElementById(id);
      if (!el) continue;
      const at = onScreen(map, body);
      el.style.display = at ? 'block' : 'none';
      if (at) el.style.transform = `translate(${at.x}px, ${at.y}px) translate(-50%, -50%)`;
    }
  }
  function show(map, state) {
    current = state;
    const disc = document.getElementById('skyMoon');
    if (disc) disc.innerHTML = `<svg width="34" height="34" viewBox="0 0 34 34">${moonSvg(17, 17, 15, state.phase)}</svg>`;
    redraw(map);
  }

  const api = { sun, moon, phase, istDate, istNow, dayInfo, show, redraw };
  if (typeof module !== 'undefined') module.exports = api;
  else root.SKY = api;
})(typeof window !== 'undefined' ? window : globalThis);
