// Every Little Room, the room format. One scene for every piece: the house at night, a numbered door, the room with the maker's
// photo at its true size, the fact, the closing line and the name. window.load(timeline) builds it from data; window.seek(t)
// draws time t. Deterministic: nothing depends on the clock. All art here is our own, drawn in code; the only picture that is not
// ours is the maker's product photo, which is placed, scaled and lit by compositing, never redrawn.
(() => {
  'use strict';
  const W = 540, H = 960, NS = 'http://www.w3.org/2000/svg';
  const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  const lerp = (a, b, k) => a + (b - a) * k;
  const seg = (t, a, b) => clamp((t - a) / (b - a));
  const E = {
    io: (k) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2),
    out: (k) => 1 - Math.pow(1 - k, 3),
    in: (k) => k * k * k,
    sine: (k) => 0.5 - 0.5 * Math.cos(Math.PI * k),
    back: (k) => { const c1 = 1.5, c3 = c1 + 1; return 1 + c3 * Math.pow(k - 1, 3) + c1 * Math.pow(k - 1, 2); },
  };
  const rand = (seed) => { let s = seed >>> 0 || 1; return () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 4294967296; }; };
  const S = (tag, attrs = {}, parent, text) => {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (text != null) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  };
  const D = (cls, parent, html) => { const e = document.createElement('div'); if (cls) e.className = cls; if (html != null) e.innerHTML = html; if (parent) parent.appendChild(e); return e; };
  const CV = (parent, w, h, scale, x = 0, y = 0) => {
    const c = document.createElement('canvas');
    c.width = Math.round(w * scale); c.height = Math.round(h * scale);
    Object.assign(c.style, { position: 'absolute', left: x + 'px', top: y + 'px', width: w + 'px', height: h + 'px' });
    if (parent) parent.appendChild(c);
    const g = c.getContext('2d'); g.setTransform(scale, 0, 0, scale, 0, 0);
    return [c, g];
  };
  const bump = (t, peak, rise, fall) => (t < peak - rise || t > peak + fall ? 0 : t <= peak ? E.in(seg(t, peak - rise, peak)) : 1 - E.out(seg(t, peak, peak + fall)));
  const camAt = (keys, t) => {
    if (t <= keys[0][0]) return keys[0].slice(1, 4);
    for (let i = 0; i < keys.length - 1; i++) {
      const a = keys[i], b = keys[i + 1];
      if (t <= b[0]) {
        const k = (b[4] || E.io)(seg(t, a[0], b[0]));
        return [lerp(a[1], b[1], k), lerp(a[2], b[2], k), Math.exp(lerp(Math.log(a[3]), Math.log(b[3]), k))];
      }
    }
    return keys[keys.length - 1].slice(1, 4);
  };
  const mono = (keys) => { for (let i = 1; i < keys.length; i++) keys[i][0] = Math.max(keys[i][0], keys[i - 1][0] + 0.05); return keys; };
  const setCam = (node, [cx, cy, s]) => { node.style.transform = `translate(${(W / 2 - cx * s).toFixed(3)}px, ${(H / 2 - cy * s).toFixed(3)}px) scale(${s.toFixed(5)})`; };
  const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');

  let TL, P, T, C, EV, L, PAL, ROOM, HOUSE;
  const BOARD = { x: 412, y: 66, w: 172 }; // the pinned sheet that carries the curious thing (checklist, note)
  const R = {}; // nodes
  const img = {};

  // ------------------------------------------------------------------ geometry shared by the exterior
  const ARCH = 24;
  const arch = (b, pad) => { const x = b.x - pad, y = b.y - pad, w = b.w + 2 * pad, h = b.h + 2 * pad, r = ARCH + pad; return `M${x} ${y + h} V${y + r} Q${x} ${y} ${x + r} ${y} H${x + w - r} Q${x + w} ${y} ${x + w} ${y + r} V${y + h} Z`; };
  const SLOT = (n) => ((n - 1) % T.house.rooms) + 1; // rooms 11 to 20 are the next house on the street
  const ROOMBOX = (n) => { const k = SLOT(n), r = Math.floor((k - 1) / 2), c = (k - 1) % 2; return { x: 104 + c * 176, y: 346 + r * 104, w: 156, h: 88 }; };

  // ------------------------------------------------------------------ the house at night (exterior)
  function buildExterior(stage) {
    const layer = D('layer', stage); layer.id = 'ext';
    const world = D('world', layer); R.extWorld = world;
    const svg = S('svg', { class: 'full', viewBox: `0 0 ${W} ${H}`, width: W, height: H }, world);
    const defs = S('defs', {}, svg);
    defs.innerHTML = `
      <linearGradient id="sky" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2="900"><stop offset="0" stop-color="${SKY[0]}"/><stop offset=".62" stop-color="${SKY[1]}"/><stop offset="1" stop-color="${SKY[2]}"/></linearGradient>
      <radialGradient id="halo"><stop offset="0" stop-color="#FFF1C4" stop-opacity=".55"/><stop offset="1" stop-color="#FFF1C4" stop-opacity="0"/></radialGradient>
      <linearGradient id="snow" gradientUnits="userSpaceOnUse" x1="0" y1="850" x2="0" y2="1500"><stop offset="0" stop-color="#efe9fb"/><stop offset=".5" stop-color="#d9d0ee"/><stop offset="1" stop-color="#b9acdc"/></linearGradient>
      <linearGradient id="roofg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${HOUSE.roof[0]}"/><stop offset="1" stop-color="${HOUSE.roof[1]}"/></linearGradient>
      <linearGradient id="wallg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${HOUSE.wall[0]}"/><stop offset="1" stop-color="${HOUSE.wall[1]}"/></linearGradient>
      <linearGradient id="doorshade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".10"/><stop offset="1" stop-color="#140c33" stop-opacity=".28"/></linearGradient>
      <radialGradient id="bulb"><stop offset="0" stop-color="#fff6d8" stop-opacity=".95"/><stop offset=".35" stop-color="#ffd27a" stop-opacity=".5"/><stop offset="1" stop-color="#ffd27a" stop-opacity="0"/></radialGradient>
      <radialGradient id="litwin"><stop offset="0" stop-color="#ffe3a3"/><stop offset="1" stop-color="#f3a64f"/></radialGradient>
      <pattern id="shingle" width="24" height="14" patternUnits="userSpaceOnUse"><path d="M0 14a6 7 0 0 0 12 0a6 7 0 0 0 12 0M-6 7a6 7 0 0 0 12 0a6 7 0 0 0 12 0a6 7 0 0 0 12 0" fill="none" stroke="#fff" stroke-opacity=".13" stroke-width="1.4"/></pattern>
      <pattern id="brick" width="20" height="10" patternUnits="userSpaceOnUse"><path d="M0 .5h20M0 5.5h20M10 .5v5M0 5.5v5M20 5.5v5" stroke="#000" stroke-opacity=".12" stroke-width="1" fill="none"/></pattern>`;
    S('rect', { x: -800, y: -800, width: 2140, height: 2600, fill: 'url(#sky)' }, svg);
    // the same house on another evening: its street stands on either side, under one of four skies, so two rooms never open on the same picture
    const side = () => S('g', SIDE > 0 ? {} : { transform: 'translate(540 0) scale(-1 1)' }, svg);
    // moon and stars
    const moon = side();
    S('circle', { cx: 96, cy: 122, r: 92, fill: 'url(#halo)' }, moon);
    S('path', { d: 'M88 88a36 36 0 1 0 32 54a29 29 0 1 1-32-54z', fill: '#FFE9B0' }, moon);
    const stars = S('g', {}, svg); R.stars = [];
    const rs = rand(7);
    for (let i = 0; i < 130; i++) {
      const x = -320 + rs() * 1180, y = -420 + rs() * 720;
      if (Math.hypot(x - 96, y - 122) < 70) continue;
      R.stars.push([S('circle', { cx: x.toFixed(1), cy: y.toFixed(1), r: (0.6 + rs() * 1.2).toFixed(2), fill: '#FFF7E0' }, stars), rs() * 6.28, 0.6 + rs() * 1.8]);
    }
    // the street far behind: hills, small houses, pines, a few lit windows
    const street = side();
    S('path', { d: 'M-800 780 Q-500 720 -300 770 Q-160 730 0 790 Q70 744 140 772 Q220 716 300 760 Q380 724 450 756 Q500 736 540 748 Q700 720 860 770 Q1100 730 1340 760 V1800 H-800Z', fill: '#2a2358' }, street);
    const far = S('g', {}, street);
    const fh = [[24, 760, 34, 26], [480, 742, 40, 30], [430, 752, 26, 22], [-180, 752, 44, 30], [-96, 764, 30, 22], [-300, 748, 36, 26], [600, 746, 42, 30], [700, 758, 30, 24], [800, 744, 38, 28]];
    for (const [x, y, w, h] of fh) {
      S('rect', { x, y: y - h, width: w, height: h, fill: '#211b4a' }, far);
      S('path', { d: `M${x - 4} ${y - h} L${x + w / 2} ${y - h - w * 0.55} L${x + w + 4} ${y - h} Z`, fill: '#1b1640' }, far);
      S('path', { d: `M${x - 4} ${y - h} L${x + w / 2} ${y - h - w * 0.55} L${x + w + 4} ${y - h}`, fill: 'none', stroke: '#d9d0ee', 'stroke-width': 2.4, 'stroke-linejoin': 'round', opacity: 0.8 }, far);
      S('rect', { x: x + w * 0.3, y: y - h * 0.62, width: w * 0.22, height: h * 0.26, fill: '#ffd27a', opacity: 0.85 }, far);
    }
    for (const [x, y, s] of [[70, 770, 1], [96, 776, 0.8], [372, 750, 0.9], [396, 746, 1.1], [520, 744, 0.8], [-220, 760, 1.1], [-40, 780, 0.9], [-130, 770, 0.8], [650, 752, 1], [760, 764, 1.2], [880, 750, 0.9]]) {
      S('path', { d: `M${x} ${y - 46 * s} L${x + 15 * s} ${y} L${x - 15 * s} ${y} Z`, fill: '#1e3a3a' }, far);
      S('path', { d: `M${x} ${y - 46 * s} L${x + 7 * s} ${y - 26 * s} L${x - 7 * s} ${y - 26 * s} Z`, fill: '#d9d0ee', opacity: 0.75 }, far);
    }
    // chimney (behind the roof) and its smoke
    const stack = side();
    S('rect', { x: 384, y: 178, width: 30, height: 96, fill: PAL.chimney }, stack);
    S('rect', { x: 384, y: 178, width: 30, height: 96, fill: 'url(#brick)' }, stack);
    S('rect', { x: 378, y: 170, width: 42, height: 11, rx: 2, fill: '#6F5C9E' }, stack);
    S('path', { d: 'M376 172 q8 -9 21 -5 q12 -6 24 3 l0 4 h-45z', fill: '#f2ecfb' }, stack);
    R.smoke = S('g', {}, stack); R.puffs = [];
    for (let i = 0; i < 7; i++) R.puffs.push(S('circle', { r: 8, fill: '#c9bfe6' }, R.smoke));
    // house body
    S('rect', { x: 86, y: 330, width: 368, height: 544, rx: 3, fill: 'url(#wallg)' }, svg);
    S('rect', { x: 86, y: 330, width: 368, height: 9, fill: PAL.wall_top }, svg);
    for (let r = 0; r < 5; r++) S('rect', { x: 90, y: 346 + r * 104 + 94, width: 360, height: 5, fill: PAL.floor_line }, svg);
    S('rect', { x: 80, y: 866, width: 380, height: 16, rx: 2, fill: '#a88f6c' }, svg);
    // a gable: the shape that says "house" before anything else does. Wall colour, deep purple slopes, snow on them, a lit attic
    S('path', { d: 'M86 340 L270 150 L454 340 Z', fill: 'url(#wallg)' }, svg);
    for (let r = 0; r < 9; r++) S('path', { d: `M${270 - (r + 1) * 19.5} ${152 + (r + 1) * 20} H${270 + (r + 1) * 19.5}`, stroke: PAL.floor_line, 'stroke-width': 1.6, opacity: 0.55 }, svg);
    S('path', { d: 'M86 336 H454', stroke: PAL.floor_line, 'stroke-width': 6 }, svg);
    S('path', { d: 'M52 350 L270 128 L488 350', fill: 'none', stroke: HOUSE.roof[1], 'stroke-width': 34, 'stroke-linejoin': 'miter', 'stroke-linecap': 'butt' }, svg);
    S('path', { d: 'M54 346 L270 126 L486 346', fill: 'none', stroke: HOUSE.roof[0], 'stroke-width': 24, 'stroke-linejoin': 'miter' }, svg);
    S('path', { d: 'M42 340 L270 108 L498 340', fill: 'none', stroke: '#f2ecfb', 'stroke-width': 13, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }, svg);
    S('circle', { cx: 270, cy: 258, r: 27, fill: PAL.cream }, svg);
    S('circle', { cx: 270, cy: 258, r: 46, fill: 'url(#bulb)', opacity: 0.8 }, svg);
    S('circle', { cx: 270, cy: 258, r: 27, fill: PAL.cream }, svg);
    S('circle', { cx: 270, cy: 258, r: 22, fill: 'url(#litwin)' }, svg);
    S('path', { d: 'M270 236v44M248 258h44', stroke: PAL.cream, 'stroke-width': 3 }, svg);
    R.garland = [];
    const gcols = ['#ffd27a', '#E8637F', '#6CC5AE', '#7FB2EC', '#ffd27a', '#E8965B'];
    for (let i = 0; i < 22; i++) {
      const x = 66 + i * 19.4, y = 349 + Math.sin(i * 1.7) * 1.5;
      const halo = S('circle', { cx: x, cy: y, r: 9, fill: 'url(#bulb)' }, svg);
      S('circle', { cx: x, cy: y, r: 2.6, fill: gcols[i % gcols.length] }, svg);
      R.garland.push([halo, i * 1.3]);
    }
    // what says "house" at a glance: a front porch with its own door and lantern, a fence, a path in the snow
    const porch = side();
    S('path', { d: 'M448 800 L500 760 L566 800 Z', fill: 'url(#roofg)' }, porch);
    S('path', { d: 'M446 801 L500 759 L568 801', fill: 'none', stroke: '#f2ecfb', 'stroke-width': 7, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, porch);
    S('rect', { x: 454, y: 800, width: 100, height: 76, fill: 'url(#wallg)' }, porch);
    S('path', { d: 'M474 876 V830 Q474 812 490 812 Q506 812 506 830 V876 Z', fill: '#b8405a', stroke: PAL.cream, 'stroke-width': 4 }, porch);
    S('path', { d: 'M480 836 V830 Q480 819 490 819 Q500 819 500 830 V836 Z', fill: 'url(#litwin)' }, porch);
    S('circle', { cx: 500, cy: 850, r: 2, fill: '#F6C65B' }, porch);
    S('circle', { cx: 490, cy: 846, r: 7, fill: 'none', stroke: '#3d7d5f', 'stroke-width': 4 }, porch);
    S('circle', { cx: 490, cy: 853, r: 2, fill: '#E8637F' }, porch);
    S('rect', { x: 518, y: 818, width: 26, height: 28, rx: 2, fill: 'url(#litwin)', stroke: PAL.cream, 'stroke-width': 4 }, porch);
    S('path', { d: 'M531 818v28M518 832h26', stroke: PAL.cream, 'stroke-width': 2 }, porch);
    S('circle', { cx: 463, cy: 824, r: 26, fill: 'url(#bulb)' }, porch);
    S('rect', { x: 459.5, y: 818, width: 7, height: 10, rx: 1.5, fill: '#ffe3a3', stroke: '#3b3173', 'stroke-width': 1.6 }, porch);
    for (let x = -60; x < 84; x += 13) S('path', { d: `M${x} 884 V852 l4.5 -7 l4.5 7 V884 Z`, fill: '#efe6f7' }, porch);
    S('path', { d: 'M-62 860 H82 M-62 873 H82', stroke: '#d6cae8', 'stroke-width': 3.2 }, porch);
    for (let x = 570; x < 720; x += 13) S('path', { d: `M${x} 884 V852 l4.5 -7 l4.5 7 V884 Z`, fill: '#efe6f7' }, porch);
    S('path', { d: 'M568 860 H718 M568 873 H718', stroke: '#d6cae8', 'stroke-width': 3.2 }, porch);
    // the rooms: one numbered front per room; the room of this piece gets real doors (HTML, below). Rooms already told are lit windows
    const base = ROOM - SLOT(ROOM), lit = new Set(Array.from({ length: SLOT(ROOM) - 1 }, (_, i) => base + i + 1));
    for (let n = base + 1; n <= base + T.house.rooms; n++) {
      const b = ROOMBOX(n);
      S('path', { d: arch(b, 6), fill: '#d6bf95' }, svg);
      S('path', { d: arch(b, 0), fill: '#241c4c' }, svg);
      const cp = S('clipPath', { id: 'arch' + n }, svg); S('path', { d: arch(b, 0) }, cp);
      if (n !== ROOM && !lit.has(n)) drawClosedDoors(S('g', { 'clip-path': `url(#arch${n})` }, svg), b, doorColor(n));
      if (lit.has(n)) { // a told room: a warm window with its curtains, so the house fills with light
        const lg = S('g', { 'clip-path': `url(#arch${n})` }, svg);
        S('rect', { x: b.x, y: b.y, width: b.w, height: b.h, fill: 'url(#litwin)' }, lg);
        const cc = shade(T.room_walls[(n - 1) % T.room_walls.length], -0.12);
        S('path', { d: `M${b.x} ${b.y} h44 q-4 46 -26 ${b.h} h-18 Z M${b.x + b.w} ${b.y} h-44 q4 46 26 ${b.h} h18 Z`, fill: cc, opacity: 0.92 }, lg);
        S('path', { d: `M${b.x + b.w / 2} ${b.y} v${b.h} M${b.x} ${b.y + b.h * 0.46} h${b.w}`, stroke: PAL.cream, 'stroke-width': 4 }, lg);
      }
      // a ledge of snow on the frame, and a window box under it
      let sn = `M${b.x + ARCH - 6} ${b.y - 6} h${b.w - 2 * ARCH + 12} v3`;
      for (let x = b.x + b.w - ARCH + 6; x > b.x + ARCH - 6; x -= 13) sn += ` q-3.2 ${3 + ((x * 13) % 4)} -6.5 0 q-3.2 2 -6.5 0`;
      S('path', { d: sn + ' Z', fill: '#f2ecfb' }, svg);
      S('rect', { x: b.x + 10, y: b.y + b.h + 4, width: b.w - 20, height: 7, rx: 2, fill: '#9c7550' }, svg);
      for (let k = 0; k < 7; k++) S('circle', { cx: b.x + 18 + k * ((b.w - 36) / 6), cy: b.y + b.h + 3.5, r: 3.4, fill: k % 2 ? '#2f6b52' : '#3d7d5f' }, svg);
      for (let k = 0; k < 4; k++) S('circle', { cx: b.x + 24 + k * ((b.w - 48) / 3), cy: b.y + b.h + 1.5, r: 1.8, fill: k % 2 ? '#E8637F' : '#fff3df' }, svg);
      const plate = S('g', {}, svg);
      S('ellipse', { cx: b.x + b.w / 2, cy: b.y - 2, rx: 14, ry: 8, fill: PAL.cream, stroke: '#b8975c', 'stroke-width': 1.2 }, plate);
      S('text', { x: b.x + b.w / 2, y: b.y + 1.8, 'text-anchor': 'middle', 'font-family': 'Fraunces', 'font-weight': 700, 'font-size': 10.5, fill: PAL.ink }, plate, String(n));
      if (n === ROOM) R.plate = plate;
    }
    // night tint over the house; the open room and its light sit above it
    S('path', { d: 'M86 882 V340 L270 150 L454 340 V882 Z', fill: '#1c1842', opacity: 0.12 }, svg);
    // bushes and snow
    S('path', { d: 'M-800 860 Q-400 830 0 872 Q140 846 270 862 Q400 878 540 850 Q900 830 1340 866 V1900 H-800Z', fill: 'url(#snow)' }, svg);
    for (const [x, y, rx, ry] of [[70, 870, 40, 20], [116, 876, 28, 14], [470, 868, 42, 20], [424, 876, 26, 13]]) {
      S('ellipse', { cx: x, cy: y, rx, ry, fill: '#2f5a49' }, svg);
      S('ellipse', { cx: x - 3, cy: y - ry * 0.55, rx: rx * 0.8, ry: ry * 0.45, fill: '#f2ecfb' }, svg);
    }
    S('path', { d: 'M-800 905 Q-300 880 0 900 Q160 884 300 896 Q430 906 540 890 Q900 870 1340 900 V1900 H-800Z', fill: '#e4ddf3', opacity: 0.7 }, svg);

    // the room of this piece: a warm room behind two real doors
    const b = ROOMBOX(ROOM);
    R.spill = D('', world);
    Object.assign(R.spill.style, { position: 'absolute', left: b.x + b.w / 2 - 300 + 'px', top: b.y + b.h / 2 - 250 + 'px', width: '600px', height: '500px',
      background: 'radial-gradient(closest-side, rgba(255,214,140,.62), rgba(255,196,110,.22) 55%, rgba(255,196,110,0))', mixBlendMode: 'screen', opacity: 0 });
    const doors = D('doors', world); R.doors = doors;
    Object.assign(doors.style, { left: b.x + 'px', top: b.y + 'px', width: b.w + 'px', height: b.h + 'px' });
    const mini = D('', doors); R.mini = mini;
    Object.assign(mini.style, { position: 'absolute', inset: '0', overflow: 'hidden', background: ROOMWALL, borderRadius: `${ARCH}px ${ARCH}px 0 0` });
    mini.innerHTML = `<div style="position:absolute;left:0;right:0;top:62%;bottom:0;background:linear-gradient(#b98256,#7a4c31)"></div>
      <div style="position:absolute;left:22%;width:56%;top:14%;height:48%;background:#fbfaf5;box-shadow:0 1px 3px rgba(0,0,0,.25)"></div>
      <img src="${CUT_SRC}" style="position:absolute;left:50%;bottom:${(1 - P.product.base_frac) * 10 + 22}%;transform:translateX(-50%);max-width:${BESIDE ? 78 : 56}%;max-height:${BESIDE ? 74 : 46}%;">
      <div style="position:absolute;inset:0;background:radial-gradient(circle at 30% 30%, rgba(255,226,160,.55), rgba(255,180,90,.15) 60%, rgba(40,20,60,.25));mix-blend-mode:soft-light"></div>`;
    const lw = b.w / 2;
    const leaf = (side) => {
      const l = D('leaf', doors);
      Object.assign(l.style, { width: lw + 'px', [side]: '0', transformOrigin: side + ' center' });
      const face = D('face', l), back = D('back', l);
      face.style.borderRadius = back.style.borderRadius = side === 'left' ? `${ARCH}px 0 0 0` : `0 ${ARCH}px 0 0`;
      const dc = doorColor(ROOM);
      face.style.background = `linear-gradient(rgba(255,255,255,.10), rgba(20,12,51,.28)), ${dc}`;
      face.style.boxShadow = 'inset 0 0 0 1px rgba(20,10,50,.55)';
      face.innerHTML = `<div style="position:absolute;left:8px;right:8px;top:12px;height:26px;border-radius:2px;box-shadow:inset 0 0 0 1.4px rgba(255,255,255,.2),inset 0 -6px 10px rgba(0,0,0,.12)"></div>
        <div style="position:absolute;left:8px;right:8px;top:46px;bottom:8px;border-radius:2px;box-shadow:inset 0 0 0 1.4px rgba(255,255,255,.2),inset 0 -6px 10px rgba(0,0,0,.12)"></div>
        <div style="position:absolute;top:${b.h / 2 - 2.5}px;${side === 'left' ? 'right' : 'left'}:4px;width:5px;height:5px;border-radius:50%;background:#F6C65B;box-shadow:0 0 0 1px rgba(80,50,0,.4)"></div>`;
      back.style.background = `linear-gradient(90deg, rgba(255,255,255,.35), rgba(255,255,255,.1)), ${dc}`;
      return l;
    };
    R.leafL = leaf('left'); R.leafR = leaf('right');
    // the plate sits above the doors, in front of the light
    svg.appendChild(R.plate);
    R.plateGlow = S('ellipse', { cx: b.x + b.w / 2, cy: b.y - 2, rx: 22, ry: 13, fill: '#ffd27a', opacity: 0 }, svg);
    svg.insertBefore(R.plateGlow, R.plate);
    // snow in front (screen space)
    const [sc, sg] = CV(layer, W, H, 2); R.snowC = sg;
    const rr = rand(21); R.flakes = [];
    for (let i = 0; i < 150; i++) R.flakes.push({ x: rr() * W, y: rr() * H, r: 0.7 + rr() * 1.9, v: 22 + rr() * 46, a: 4 + rr() * 14, f: 0.4 + rr() * 1.2, p: rr() * 6.28, o: 0.45 + rr() * 0.5 });
    for (let i = 0; i < 9; i++) R.flakes.push({ x: rr() * W, y: rr() * H, r: 4 + rr() * 4, v: 70 + rr() * 40, a: 12 + rr() * 16, f: 0.3 + rr() * 0.6, p: rr() * 6.28, o: 0.18 + rr() * 0.12 });
    R.ext = layer;
  }

  function doorColor(n) { return shade(T.room_walls[(n - 1) % T.room_walls.length], -0.34); }
  function drawClosedDoors(svg, b, col) {
    const g = S('g', {}, svg);
    for (const [x0, w] of [[b.x + 1, b.w / 2 - 1.5], [b.x + b.w / 2 + 0.5, b.w / 2 - 1.5]]) {
      S('rect', { x: x0, y: b.y + 1, width: w, height: b.h - 2, rx: 1.5, fill: col }, g);
      S('rect', { x: x0, y: b.y + 1, width: w, height: b.h - 2, rx: 1.5, fill: 'url(#doorshade)' }, g);
      S('rect', { x: x0 + 7, y: b.y + 13, width: w - 14, height: 24, rx: 2, fill: 'none', stroke: '#fff', 'stroke-opacity': 0.18, 'stroke-width': 1.3 }, g);
      S('rect', { x: x0 + 7, y: b.y + 45, width: w - 14, height: b.h - 54, rx: 2, fill: 'none', stroke: '#fff', 'stroke-opacity': 0.18, 'stroke-width': 1.3 }, g);
    }
    S('circle', { cx: b.x + b.w / 2 - 5, cy: b.y + b.h / 2, r: 2.3, fill: '#F6C65B' }, g);
    S('circle', { cx: b.x + b.w / 2 + 5, cy: b.y + b.h / 2, r: 2.3, fill: '#F6C65B' }, g);
  }

  // ------------------------------------------------------------------ the room (interior)
  const TABLE_Y = 520, TABLE_FRONT = 600;
  const PX0 = 220 / 8.5; // pixels per inch for a toy that fits on a table: a sheet of letter paper is 220 px wide
  let PX = PX0, PAPER, SHEETS = 1, BESIDE = false, TOY; // set by layout(), from the toy's real size
  // One scale for everything in the room. A small toy sits in front of one sheet of paper; a big one brings the scale down, and the
  // sheets go up the wall beside it, one over the other, until they pass it.
  function layout() {
    const p = P.product, wIn = p.image_width_in, hIn = wIn * img.toy.h / img.toy.w, tallIn = hIn * p.base_frac;
    PX = Math.min(PX0, 262 / tallIn, 330 / wIn);
    BESIDE = PX < PX0 * 0.8;
    if (!BESIDE && tallIn * PX < 120) PX = Math.min(PX0 * 1.3, 120 / tallIn);
    const w = wIn * PX, h = hIn * PX, pw = 8.5 * PX, ph = 11 * PX;
    SHEETS = BESIDE ? Math.max(1, Math.ceil((p.size.dim === "h" ? p.size.in : tallIn) / 11 - 0.02)) : 1;
    const tx = BESIDE ? 270 - (w + 16 + pw) / 2 : 270 - w / 2;
    TOY = { x: tx, y: TABLE_Y + 2 - p.base_frac * h, w, h, top: TABLE_Y + 2 - p.base_frac * h, tallIn };
    PAPER = BESIDE ? { x: tx + w + 16, w: pw, h: ph, y: TABLE_Y - ph * SHEETS } : { x: 270 - pw / 2, w: pw, h: ph, y: TABLE_Y - ph };
    // the board with the curious thing hangs to the right, past whatever stands there
    CAL.x = BESIDE ? Math.max(440, PAPER.x + pw + 30) : 400; CAL.nail = [CAL.x + 48, 74];
    BOARD.x = Math.max(BESIDE ? 0 : 412, (BESIDE ? PAPER.x + pw : PAPER.x + PAPER.w) + 26);
  }
  const GLASS = { x: 30, y: 70, w: 110, h: 258 };
  const RB = { x0: -120, y0: -160, x1: 820, y1: 1000 }; // the room is painted past the frame, for the camera
  let ROOMWALL = '#8fcdb9', CUT_SRC = '', SKY, SIDE = 1;

  function shade(hex, k) { // k > 0 lighter, k < 0 darker
    const n = parseInt(hex.slice(1), 16); let r = n >> 16, g = (n >> 8) & 255, b = n & 255;
    const f = (v) => Math.round(k >= 0 ? v + (255 - v) * k : v * (1 + k));
    return `rgb(${f(r)},${f(g)},${f(b)})`;
  }

  function paintRoom(g) {
    // wall and wallpaper
    g.fillStyle = ROOMWALL; g.fillRect(RB.x0, RB.y0, RB.x1 - RB.x0, TABLE_Y + 2 - RB.y0);
    for (let x = RB.x0; x < RB.x1; x += 28) { g.fillStyle = 'rgba(255,255,255,.07)'; g.fillRect(x, RB.y0, 12, TABLE_Y - RB.y0); }
    const star = (x, y, r) => { g.beginPath(); g.moveTo(x, y - r); g.lineTo(x + r * 0.28, y - r * 0.28); g.lineTo(x + r, y); g.lineTo(x + r * 0.28, y + r * 0.28); g.lineTo(x, y + r); g.lineTo(x - r * 0.28, y + r * 0.28); g.lineTo(x - r, y); g.lineTo(x - r * 0.28, y - r * 0.28); g.closePath(); g.fill(); };
    for (let row = 0, y = RB.y0 + 18; y < TABLE_Y; row++, y += 34) {
      for (let x = RB.x0 + (row % 2) * 21 + 7; x < RB.x1; x += 42) {
        g.fillStyle = 'rgba(255,248,230,.42)'; star(x, y, 3.6);
        g.fillStyle = 'rgba(255,248,230,.28)'; g.beginPath(); g.arc(x + 21, y + 17, 1.3, 0, 7); g.fill();
      }
    }
    // a picture rail, and a soft ceiling shadow
    g.fillStyle = shade(ROOMWALL, -0.18); g.fillRect(RB.x0, 34, RB.x1 - RB.x0, 5);
    g.fillStyle = shade(ROOMWALL, 0.35); g.fillRect(RB.x0, 33, RB.x1 - RB.x0, 1.2);
    let gr = g.createLinearGradient(0, RB.y0, 0, 170); gr.addColorStop(0, 'rgba(20,12,45,.55)'); gr.addColorStop(1, 'rgba(20,12,45,0)');
    g.fillStyle = gr; g.fillRect(RB.x0, RB.y0, RB.x1 - RB.x0, 170 - RB.y0);

    // window: the glass is cut out, the night shows through from the layer behind
    g.save(); g.shadowColor = 'rgba(20,12,40,.35)'; g.shadowBlur = 10; g.shadowOffsetX = 3; g.shadowOffsetY = 5;
    g.fillStyle = '#f4ecdc'; g.fillRect(GLASS.x - 9, GLASS.y - 9, GLASS.w + 18, GLASS.h + 18); g.restore();
    g.fillStyle = '#e6dac4'; g.fillRect(GLASS.x - 9, GLASS.y + GLASS.h + 2, GLASS.w + 18, 7);
    g.clearRect(GLASS.x, GLASS.y, GLASS.w, GLASS.h);
    g.fillStyle = '#f4ecdc'; g.fillRect(GLASS.x + GLASS.w / 2 - 3, GLASS.y, 6, GLASS.h); g.fillRect(GLASS.x, GLASS.y + 120, GLASS.w, 6);
    g.fillStyle = 'rgba(0,0,0,.12)'; g.fillRect(GLASS.x, GLASS.y, GLASS.w, 3); g.fillRect(GLASS.x, GLASS.y, 3, GLASS.h);
    g.save(); g.shadowColor = 'rgba(20,12,40,.4)'; g.shadowBlur = 8; g.shadowOffsetY = 5;
    g.fillStyle = '#f7f0e2'; g.fillRect(GLASS.x - 16, GLASS.y + GLASS.h + 9, GLASS.w + 32, 11); g.restore();
    // curtains, rod and the wire of the string lights
    const curtain = (x0, dir) => {
      const top = 46, tie = 254, bot = 380;
      g.beginPath();
      if (dir > 0) { g.moveTo(x0, top); g.lineTo(x0 + 46, top); g.bezierCurveTo(x0 + 40, 140, x0 + 22, 220, x0 + 20, tie); g.bezierCurveTo(x0 + 26, 300, x0 + 44, 350, x0 + 40, bot); g.lineTo(x0, bot); }
      else { g.moveTo(x0, top); g.lineTo(x0 - 46, top); g.bezierCurveTo(x0 - 40, 140, x0 - 22, 220, x0 - 20, tie); g.bezierCurveTo(x0 - 26, 300, x0 - 44, 350, x0 - 40, bot); g.lineTo(x0, bot); }
      g.closePath();
      const cg = g.createLinearGradient(x0 - 46, 0, x0 + 46, 0);
      for (let i = 0; i <= 8; i++) cg.addColorStop(i / 8, i % 2 ? '#e98f74' : '#f6b08f');
      g.save(); g.shadowColor = 'rgba(20,12,40,.35)'; g.shadowBlur = 12; g.shadowOffsetX = dir * 4; g.shadowOffsetY = 4; g.fillStyle = cg; g.fill(); g.restore();
      g.fillStyle = 'rgba(255,240,220,.18)'; g.fill();
      g.fillStyle = '#c9603f'; g.fillRect(dir > 0 ? x0 + 12 : x0 - 30, tie - 4, 18, 8);
    };
    curtain(2, 1); curtain(168, -1);
    g.fillStyle = '#9a6a43'; g.fillRect(0, 42, 176, 6); g.beginPath(); g.arc(176, 45, 5, 0, 7); g.fill();
    g.strokeStyle = '#2f4a3a'; g.lineWidth = 1.3; g.beginPath(); g.moveTo(6, 52);
    for (let x = 6; x <= 170; x += 4) g.lineTo(x, 52 + 18 * (1 - Math.pow((x - 88) / 82, 2)));
    g.stroke();

    // the sheet of letter paper, taped to the wall (or several, one over the other, beside a big toy)
    const tape = (x, y, a, c, k) => { g.save(); g.translate(x, y); g.rotate(a); g.scale(k, k); g.fillStyle = c; g.fillRect(-22, -7, 44, 14); g.fillStyle = 'rgba(255,255,255,.25)'; g.fillRect(-22, -7, 44, 3); g.restore(); };
    const k = Math.max(0.45, PX / PX0);
    for (let i = 0; i < SHEETS; i++) {
      const y = TABLE_Y - PAPER.h * (i + 1);
      g.save(); g.shadowColor = 'rgba(20,12,40,.32)'; g.shadowBlur = 9; g.shadowOffsetX = 4; g.shadowOffsetY = 4;
      g.fillStyle = i % 2 ? '#f3f0e8' : '#fbfaf5'; g.fillRect(PAPER.x, y, PAPER.w, PAPER.h); g.restore();
      gr = g.createLinearGradient(PAPER.x, y, PAPER.x + PAPER.w, y + PAPER.h);
      gr.addColorStop(0, 'rgba(255,240,210,.25)'); gr.addColorStop(1, 'rgba(60,40,90,.10)'); g.fillStyle = gr; g.fillRect(PAPER.x, y, PAPER.w, PAPER.h);
      if (i) { g.fillStyle = 'rgba(60,40,90,.28)'; g.fillRect(PAPER.x, y + PAPER.h - 0.6, PAPER.w, 1.2); }
      tape(PAPER.x + 12 * k, y + 3 * k, -0.5, 'rgba(232,99,127,.62)', k);
      tape(PAPER.x + PAPER.w - 12 * k, y + 3 * k, 0.45, 'rgba(246,198,91,.7)', k);
    }

    // the table: top, back shadow, front edge and apron, with grain
    gr = g.createLinearGradient(0, TABLE_Y, 0, TABLE_FRONT); gr.addColorStop(0, '#9c6640'); gr.addColorStop(1, '#bf8a5c');
    g.fillStyle = gr; g.fillRect(RB.x0, TABLE_Y, RB.x1 - RB.x0, TABLE_FRONT - TABLE_Y);
    const rg = rand(5);
    for (let i = 0; i < 70; i++) {
      const y = TABLE_Y + rg() * (TABLE_FRONT - TABLE_Y), a = 0.04 + rg() * 0.08, amp = 0.6 + rg() * 1.8, ph = rg() * 6.28;
      g.strokeStyle = `rgba(70,35,15,${a})`; g.lineWidth = 0.6 + rg() * 1.2; g.beginPath();
      for (let x = RB.x0; x <= RB.x1; x += 12) g.lineTo(x, y + Math.sin(x * 0.012 + ph) * amp + Math.sin(x * 0.05 + ph * 2) * 0.4);
      g.stroke();
    }
    gr = g.createLinearGradient(0, TABLE_Y, 0, TABLE_Y + 16); gr.addColorStop(0, 'rgba(30,15,10,.45)'); gr.addColorStop(1, 'rgba(30,15,10,0)');
    g.fillStyle = gr; g.fillRect(RB.x0, TABLE_Y, RB.x1 - RB.x0, 16);
    g.fillStyle = '#e0ae7a'; g.fillRect(RB.x0, TABLE_FRONT - 2, RB.x1 - RB.x0, 3);
    gr = g.createLinearGradient(0, TABLE_FRONT, 0, RB.y1); gr.addColorStop(0, '#7a4a2c'); gr.addColorStop(0.35, '#4f2f1d'); gr.addColorStop(1, '#22140e');
    g.fillStyle = gr; g.fillRect(RB.x0, TABLE_FRONT + 1, RB.x1 - RB.x0, RB.y1 - TABLE_FRONT);
    for (let i = 0; i < 40; i++) {
      const y = TABLE_FRONT + 4 + rg() * 120, a = 0.05 + rg() * 0.07;
      g.strokeStyle = `rgba(20,8,4,${a})`; g.lineWidth = 0.8; g.beginPath();
      for (let x = RB.x0; x <= RB.x1; x += 14) g.lineTo(x, y + Math.sin(x * 0.01 + i) * 1.5);
      g.stroke();
    }

    // a mug of cocoa, with a little house on it
    const mk = PX / PX0, mugR = BESIDE ? Math.max(46, TOY.x - 14) : Math.min(134, TOY.x - 12);
    g.save(); g.translate(mugR, 586); g.scale(mk, mk); g.translate(-134, -586);
    const mx = 50, mw = 84, mt = 490, mb = 586;
    g.fillStyle = 'rgba(30,12,8,.35)'; g.beginPath(); g.ellipse(mx + mw / 2 + 4, mb + 2, mw / 2 + 8, 6, 0, 0, 7); g.fill();
    g.strokeStyle = '#d4566f'; g.lineWidth = 10; g.beginPath(); g.ellipse(mx - 2, mt + 46, 16, 22, 0, Math.PI * 0.5, Math.PI * 1.5); g.stroke();
    gr = g.createLinearGradient(mx, 0, mx + mw, 0);
    gr.addColorStop(0, '#b8405a'); gr.addColorStop(0.28, '#f08da0'); gr.addColorStop(0.5, '#e8637f'); gr.addColorStop(1, '#a3354e');
    g.fillStyle = gr; g.beginPath(); g.moveTo(mx, mt); g.lineTo(mx, mb - 8); g.quadraticCurveTo(mx, mb, mx + 10, mb); g.lineTo(mx + mw - 10, mb); g.quadraticCurveTo(mx + mw, mb, mx + mw, mb - 8); g.lineTo(mx + mw, mt); g.closePath(); g.fill();
    g.fillStyle = '#fff3df'; g.beginPath(); g.ellipse(mx + mw / 2, mt, mw / 2, 8, 0, 0, 7); g.fill();
    g.fillStyle = '#6b3f2a'; g.beginPath(); g.ellipse(mx + mw / 2, mt + 1, mw / 2 - 5, 5.5, 0, 0, 7); g.fill();
    g.fillStyle = '#8a5638'; g.beginPath(); g.ellipse(mx + mw / 2 - 8, mt + 0.5, 12, 2.4, 0, 0, 7); g.fill();
    g.fillStyle = 'rgba(255,243,223,.92)';
    const hx = mx + mw / 2, hy = mt + 50;
    g.beginPath(); g.moveTo(hx - 13, hy - 4); g.quadraticCurveTo(hx, hy - 22, hx + 13, hy - 4); g.lineTo(hx + 13, hy + 14); g.lineTo(hx - 13, hy + 14); g.closePath(); g.fill();
    g.fillStyle = '#ffc964'; g.fillRect(hx - 8, hy + 1, 6, 6); g.fillStyle = '#b8405a'; g.fillRect(hx + 2, hy + 1, 6, 6); g.fillRect(hx - 3, hy + 8, 6, 6);
    g.restore(); R.mug = { x: mugR - 50 * mk, y: 586 - 102 * mk, k: mk };

    // a 12-inch ruler lying on the table, its zero under the toy's left edge
    const r0 = BESIDE ? TOY.x : PAPER.x, rx0 = r0 - 8, ry = 580, rlen = 12 * PX + 16, fine = PX > 16; R.ruler0 = r0;
    g.fillStyle = 'rgba(30,12,8,.35)'; g.fillRect(rx0 + 3, ry + 20, rlen, 5);
    gr = g.createLinearGradient(0, ry, 0, ry + 22); gr.addColorStop(0, '#f4dca6'); gr.addColorStop(0.8, '#e2bf7f'); gr.addColorStop(1, '#b48a4f');
    g.fillStyle = gr; g.fillRect(rx0, ry, rlen, 22);
    g.strokeStyle = 'rgba(60,35,10,.85)'; g.fillStyle = 'rgba(60,35,10,.9)'; g.font = '700 7.5px Figtree'; g.textAlign = 'center';
    for (let i = 0; i <= 96; i++) {
      if (!fine && i % 4) continue;
      const x = r0 + (i / 8) * PX, len = i % 8 === 0 ? 8 : i % 4 === 0 ? 5.5 : i % 2 === 0 ? 3.8 : 2.4;
      g.lineWidth = i % 8 === 0 ? 0.9 : 0.6; g.beginPath(); g.moveTo(x, ry); g.lineTo(x, ry + len); g.stroke();
      if (i % 8 === 0 && i > 0 && i < 96 && (fine || i % 24 === 0)) g.fillText(String(i / 8), x, ry + 16.5);
    }
    g.font = '700 5px Figtree'; g.textAlign = 'left'; if (fine) g.fillText('INCHES', rx0 + 3, ry + 19.5);

    // the lamp's warm light from the left, and shade to the right
    g.globalCompositeOperation = 'soft-light';
    gr = g.createRadialGradient(10, 360, 10, 10, 360, 640); gr.addColorStop(0, 'rgba(255,214,150,.95)'); gr.addColorStop(0.5, 'rgba(255,200,130,.35)'); gr.addColorStop(1, 'rgba(255,200,130,0)');
    g.fillStyle = gr; g.fillRect(RB.x0, RB.y0, RB.x1 - RB.x0, RB.y1 - RB.y0);
    g.globalCompositeOperation = 'multiply';
    gr = g.createRadialGradient(240, 420, 160, 240, 420, 640); gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(1, 'rgba(120,95,150,1)');
    g.fillStyle = gr; g.fillRect(RB.x0, RB.y0, RB.x1 - RB.x0, RB.y1 - RB.y0);
    g.globalCompositeOperation = 'source-over';
  }

  function paintNight(g, w, h) { // the view through the window
    const gr = g.createLinearGradient(0, 0, 0, h); gr.addColorStop(0, '#1c1842'); gr.addColorStop(0.7, '#3b3173'); gr.addColorStop(1, '#5d4688');
    g.fillStyle = gr; g.fillRect(0, 0, w, h);
    const rs = rand(3);
    for (let i = 0; i < 24; i++) { g.fillStyle = `rgba(255,247,224,${0.4 + rs() * 0.5})`; g.beginPath(); g.arc(rs() * w, rs() * h * 0.55, 0.4 + rs() * 0.8, 0, 7); g.fill(); }
    g.fillStyle = '#FFE9B0'; g.beginPath(); g.arc(w - 18, 26, 11, 0, 7); g.fill();
    g.fillStyle = '#2a2560'; g.beginPath(); g.arc(w - 13, 22, 10, 0, 7); g.fill();
    // roofs across the street, under snow, with lit windows
    const roofs = [[-6, 196, 52, 40], [40, 186, 46, 52], [78, 200, 44, 36]];
    for (const [x, y, rw, rh] of roofs) {
      g.fillStyle = '#231d4d'; g.fillRect(x, y, rw, h - y);
      g.beginPath(); g.moveTo(x - 5, y); g.lineTo(x + rw / 2, y - rh * 0.6); g.lineTo(x + rw + 5, y); g.closePath(); g.fill();
      g.strokeStyle = '#e6def6'; g.lineWidth = 3; g.lineJoin = 'round'; g.beginPath(); g.moveTo(x - 5, y); g.lineTo(x + rw / 2, y - rh * 0.6); g.lineTo(x + rw + 5, y); g.stroke();
      g.fillStyle = '#ffd27a'; g.fillRect(x + rw * 0.3, y + 12, 9, 11); g.fillStyle = 'rgba(255,210,122,.25)'; g.fillRect(x + rw * 0.3 - 4, y + 8, 17, 19);
    }
    g.fillStyle = '#e9e2f7'; g.fillRect(0, h - 16, w, 16);
  }

  function buildInterior(stage) {
    const layer = D('layer', stage); layer.id = 'int';
    const world = D('world', layer); R.intWorld = world;
    // night through the window (redrawn each frame for the snow)
    const [, gg] = CV(world, GLASS.w, GLASS.h, 3, GLASS.x, GLASS.y); R.glass = gg;
    const off = document.createElement('canvas'); off.width = GLASS.w * 3; off.height = GLASS.h * 3;
    const og = off.getContext('2d'); og.scale(3, 3); paintNight(og, GLASS.w, GLASS.h); R.nightImg = off;
    const rr = rand(31); R.wflakes = [];
    for (let i = 0; i < 46; i++) R.wflakes.push({ x: rr() * GLASS.w, y: rr() * GLASS.h, r: 0.5 + rr() * 1.4, v: 12 + rr() * 26, a: 3 + rr() * 6, f: 0.5 + rr(), p: rr() * 6.28 });
    // the room, painted once at 3x for the camera's push-ins
    const [, rg] = CV(world, RB.x1 - RB.x0, RB.y1 - RB.y0, 3, RB.x0, RB.y0); rg.translate(-RB.x0, -RB.y0); paintRoom(rg);
    // string-light bulbs and steam
    const [, fg] = CV(world, W, H, 2); R.fx = fg;
    // the calendar (vector, so the push-in stays sharp)
    if (P.fact.kind === 'calendar') { R.cal = S('svg', { class: 'full', viewBox: `0 0 ${W} ${H}` }, world); buildCalendar(R.cal); }
    else buildBoard(world);
    // the name card, pinned to the wall
    const nc = P.name_card;
    R.card = D('', world, `<div style="position:absolute;left:50%;top:-6px;width:12px;height:12px;margin-left:-6px;border-radius:50%;background:radial-gradient(circle at 35% 30%,#ff9fb2,#c23a5a 60%,#8d2240);box-shadow:1px 2px 2px rgba(0,0,0,.35)"></div>
      <div class="disp" style="font-size:${Math.min(40, Math.floor(300 / nc.name.length))}px;font-weight:650;color:${PAL.ink};line-height:1;letter-spacing:-.01em;white-space:nowrap">${esc(nc.name)}</div>
      <div style="margin-top:5px;font-weight:800;font-size:14px;color:#b8305f;text-wrap:balance">${esc(nc.lines[0])}</div>
      <div style="margin-top:3px;font-weight:650;font-size:11px;line-height:1.25;color:#5f5373;text-wrap:balance">${esc(nc.lines[1] || '')}</div>`);
    Object.assign(R.card.style, { position: 'absolute', left: '160px', top: '58px', width: '200px', boxSizing: 'border-box', padding: '13px 14px 11px', textAlign: 'center',
      background: 'linear-gradient(#fffdf6,#f6eedc)', borderRadius: '3px', boxShadow: '5px 7px 12px rgba(20,10,40,.38)', transformOrigin: '50% 0%' });
    // the maker's photo: shadows, the photo, and the room's light laid over it
    const pr = productRect();
    R.contact = D('', world);
    Object.assign(R.contact.style, { position: 'absolute', left: pr.x - 14 + 'px', top: TABLE_Y + 6 + 'px', width: pr.w + 28 + 'px', height: pr.y + pr.h - TABLE_Y + 6 + 'px',
      background: 'radial-gradient(closest-side, rgba(35,16,8,.55), rgba(35,16,8,.18) 70%, rgba(35,16,8,0))' });
    R.cast = document.createElement('img'); R.cast.src = CUT_SRC; world.appendChild(R.cast);
    Object.assign(R.cast.style, { position: 'absolute', left: pr.x + 'px', top: pr.y + 'px', width: pr.w + 'px', height: pr.h + 'px', filter: 'brightness(0) blur(4px)', opacity: '.26',
      transformOrigin: '50% 100%', transform: 'translate(13px,-5px) skewX(-12deg) scaleY(.97)' });
    R.toy = document.createElement('img'); R.toy.src = CUT_SRC; world.appendChild(R.toy);
    Object.assign(R.toy.style, { position: 'absolute', left: pr.x + 'px', top: pr.y + 'px', width: pr.w + 'px', height: pr.h + 'px' });
    R.wrap = D('', world);
    Object.assign(R.wrap.style, { position: 'absolute', left: pr.x + 'px', top: pr.y + 'px', width: pr.w + 'px', height: pr.h + 'px', mixBlendMode: 'soft-light',
      background: 'linear-gradient(110deg, rgba(255,205,140,.55) 0%, rgba(255,205,140,.12) 45%, rgba(45,25,70,.35) 100%)',
      webkitMaskImage: `url(${CUT_SRC})`, webkitMaskSize: '100% 100%', maskImage: `url(${CUT_SRC})`, maskSize: '100% 100%' });
    // annotations: labels, the measure, the paper's label, the ruler, the tag
    R.ann = S('svg', { class: 'full', viewBox: `0 0 ${W} ${H}` }, world);
    buildAnnotations(R.ann, pr);
    R.int = layer;
  }

  const productRect = () => TOY;

  // calendar: December 2026 on top, January 2027 under it; the top page flips over the binding
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const CAL = { x: 400, y: 88, w: 96, h: 148, nail: [448, 74] };
  function calPage(parent, month, year, mark) {
    const g = S('g', {}, parent);
    const { x, y, w, h } = CAL;
    S('rect', { x, y, width: w, height: h, rx: 2, fill: '#fffaf0' }, g);
    S('rect', { x, y, width: w, height: 15, rx: 2, fill: '#E8637F' }, g);
    S('text', { x: x + w / 2, y: y + 10.8, 'text-anchor': 'middle', 'font-family': 'Figtree', 'font-weight': 800, 'font-size': 8.2, 'letter-spacing': 1.1, fill: '#fff' }, g, MONTHS[month].toUpperCase() + ' ' + year);
    const days = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];
    const cw = (w - 10) / 7;
    days.forEach((d, i) => S('text', { x: x + 5 + cw * (i + 0.5), y: y + 26, 'text-anchor': 'middle', 'font-family': 'Figtree', 'font-weight': 800, 'font-size': 6.2, fill: '#8a7a9a' }, g, d));
    const first = new Date(Date.UTC(year, month, 1)).getUTCDay();
    const n = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
    const pos = {};
    for (let d = 1; d <= n; d++) {
      const i = first + d - 1, c = i % 7, r = Math.floor(i / 7);
      const cx = x + 5 + cw * (c + 0.5), cy = y + 39 + r * 17.5;
      pos[d] = [cx, cy];
      S('text', { x: cx, y: cy, 'text-anchor': 'middle', 'font-family': 'Figtree', 'font-weight': d === mark ? 800 : 650, 'font-size': 8, fill: PAL.ink }, g, String(d));
    }
    return { g, pos };
  }
  function buildCalendar(svg) {
    const [nx, ny] = CAL.nail, f = P.fact;
    S('path', { d: `M${CAL.x + 14} ${CAL.y + 2} L${nx} ${ny} L${CAL.x + CAL.w - 14} ${CAL.y + 2}`, fill: 'none', stroke: '#6b5a7e', 'stroke-width': 0.9 }, svg);
    S('circle', { cx: nx, cy: ny, r: 2.4, fill: '#8a7a9a' }, svg);
    S('rect', { x: CAL.x + 3, y: CAL.y + 4, width: CAL.w, height: CAL.h, rx: 2, fill: 'rgba(20,10,40,.28)' }, svg);
    const toM = MONTHS.indexOf(f.to.month), fromM = MONTHS.indexOf(f.from.month);
    const jan = calPage(svg, toM, f.to.year, f.to.day);
    const [cx, cy] = jan.pos[f.to.day];
    R.circle = S('ellipse', { cx, cy: cy - 2.8, rx: 8.5, ry: 7.5, fill: 'none', stroke: '#d1284f', 'stroke-width': 1.8, 'stroke-linecap': 'round', transform: `rotate(-12 ${cx} ${cy - 3})` }, svg);
    R.circleLen = 2 * Math.PI * 8;
    R.circle.setAttribute('stroke-dasharray', R.circleLen); R.circle.setAttribute('stroke-dashoffset', R.circleLen);
    const decG = S('g', {}, svg); R.dec = decG;
    const front = S('g', {}, decG), back = S('g', {}, decG);
    const dec = calPage(front, fromM, f.from.year, 25);
    if (fromM === 11 && dec.pos[25]) { // Christmas Day, marked with a soft dot
      const [tx, ty] = dec.pos[25];
      S('circle', { cx: tx, cy: ty - 2.8, r: 6.4, fill: '#6CC5AE', opacity: 0.45 }, front);
    }
    S('rect', { x: CAL.x, y: CAL.y, width: CAL.w, height: CAL.h, rx: 2, fill: '#efe6d4' }, back);
    R.decFront = front; R.decBack = back;
    // note under the calendar
    R.calNote = S('g', { opacity: 0 }, svg);
    S('text', { x: CAL.x + CAL.w / 2, y: CAL.y + CAL.h + 17, 'text-anchor': 'middle', 'font-family': 'Fraunces', 'font-weight': 650, 'font-size': 11.5, fill: PAL.ink }, R.calNote, f.note);
    S('text', { x: CAL.x + CAL.w / 2, y: CAL.y + CAL.h + 29, 'text-anchor': 'middle', 'font-family': 'Figtree', 'font-weight': 700, 'font-size': 7.4, fill: '#3e3560' }, R.calNote, f.price);
  }

  // the pinned sheet: a checklist (in the box, not in the box) or a note (one thing written large, maybe stamped)
  function buildBoard(world) {
    const f = P.fact, b = D('board', world); R.board = b;
    Object.assign(b.style, { left: BOARD.x + 'px', top: BOARD.y + 'px', width: BOARD.w + 'px' });
    D('pin', b);
    R.items = [];
    if (f.kind === 'checklist') {
      D('btitle', b, esc(f.title));
      f.items.forEach((it) => {
        const row = D('brow' + (it.ok ? '' : ' no'), b, `<svg width="18" height="18" viewBox="0 0 18 18"><rect x="1.6" y="1.6" width="14.8" height="14.8" rx="3" fill="none" stroke="#8a7a9a" stroke-width="1.3"/><path d="${it.ok ? 'M4 9.4 L7.8 13.4 L15.6 3' : 'M4.4 4.4 L13.8 13.8 M13.8 4.4 L4.4 13.8'}" fill="none" stroke="${it.ok ? '#2f8f6b' : '#d1284f'}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg><span>${esc(it.text)}</span>`);
        const path = row.querySelector('path'), len = it.ok ? 19 : 27;
        path.setAttribute('stroke-dasharray', len); path.setAttribute('stroke-dashoffset', len);
        R.items.push({ row, path, len });
      });
    } else {
      if (f.title) D('btitle small', b, esc(f.title));
      f.lines.forEach((ln) => { const row = D('bline ' + (ln.size || 'small'), b, esc(ln.text)); if (ln.size === 'big' && ln.text.length <= 16) Object.assign(row.style, { whiteSpace: 'nowrap', fontSize: Math.min(34, (BOARD.w - 34) / (ln.text.length * 0.54)) + 'px' }); R.items.push({ row }); });
    }
    if (f.stamp) { b.style.paddingBottom = '62px'; R.stamp = D('bstamp', b, esc(f.stamp.text)); }
  }
  function drawBoard(t) {
    R.items.forEach((it, i) => {
      const t0 = EV.items[i], k = E.out(seg(t, t0, t0 + 0.22));
      if (it.path) {
        it.row.style.opacity = (0.28 + 0.72 * k).toFixed(3);
        it.path.setAttribute('stroke-dashoffset', (it.len * (1 - E.io(seg(t, t0, t0 + 0.3)))).toFixed(2));
      } else {
        it.row.style.opacity = k.toFixed(3);
        it.row.style.transform = `translateY(${(5 * (1 - k)).toFixed(2)}px)`;
      }
    });
    if (R.stamp) {
      const k = seg(t, EV.stamp, EV.stamp + 0.16);
      R.stamp.style.opacity = k > 0 ? 0.94 : 0;
      R.stamp.style.transform = `translate(-50%, 0) rotate(-9deg) scale(${(2.1 - 1.1 * E.out(k)).toFixed(3)})`;
    }
  }

  function tagShape(parent, x, y, w, h, fill, stroke) {
    return S('rect', { x, y, width: w, height: h, rx: h / 2, fill, stroke: stroke || 'none' }, parent);
  }
  function buildAnnotations(svg, pr) {
    const p = P.product;
    R.labels = [];
    (p.labels || []).forEach((lb, i) => {
      const ax = pr.x + lb.at[0] * pr.w, ay = pr.y + lb.at[1] * pr.h;
      const tw = lb.text.length * 6.35 + 20, th = 22;
      const up = lb.up ?? 74, tx = Math.min(Math.max(ax - tw / 2 + (lb.dx ?? (i === 0 ? -18 : 14)), BESIDE ? 24 : 150), 500 - tw), ty = ay - up - (i === 0 ? 0 : 14);
      const g = S('g', { opacity: 0 }, svg);
      const path = S('path', { d: `M${tx + tw / 2} ${ty + th} C${tx + tw / 2} ${ty + th + 22}, ${ax} ${ay - 30}, ${ax} ${ay - 4}`, fill: 'none', stroke: PAL.ink, 'stroke-width': 1.6, 'stroke-linecap': 'round' }, g);
      const len = path.getTotalLength(); path.setAttribute('stroke-dasharray', len); path.setAttribute('stroke-dashoffset', len);
      const dot = S('circle', { cx: ax, cy: ay - 2, r: 3.2, fill: PAL.ink, stroke: '#fff', 'stroke-width': 1.2, opacity: 0 }, g);
      const tag = S('g', { transform: `translate(${tx + tw / 2} ${ty + th / 2})` }, g);
      const inner = S('g', {}, tag);
      tagShape(inner, -tw / 2, -th / 2, tw, th, PAL.ink);
      S('text', { x: 0, y: 4.2, 'text-anchor': 'middle', 'font-family': 'Figtree', 'font-weight': 800, 'font-size': 11.5, fill: '#FFF3DF' }, inner, lb.text);
      let ribbon = null;
      if (i === 0 && P.fact.only) {
        ribbon = S('g', { opacity: 0 }, tag);
        const rw = P.fact.only.text.length * 5.6 + 16;
        tagShape(ribbon, -rw / 2, th / 2 + 3, rw, 17, '#ffc964');
        S('text', { x: 0, y: th / 2 + 15, 'text-anchor': 'middle', 'font-family': 'Figtree', 'font-weight': 800, 'font-size': 9.8, fill: PAL.ink }, ribbon, P.fact.only.text);
      }
      R.labels.push({ g, path, len, dot, inner, ribbon });
    });
    // the measure: across the toy's width, or up its side
    // only over the part of the picture the size measures (photos.json `span`): the box beside the toy isn't 8 inches
    const SP = P.product?.size?.span ?? [0, 1];
    const M = P.measure, ml = M.text.length * 7.2 + 18;
    R.measure = S('g', { opacity: 0 }, svg);
    if (M.dim === 'h') {
      const mx = pr.x - 13, y0 = SP[1] > 0.85 ? TABLE_Y + 2 : pr.y + SP[1] * pr.h, y1 = pr.y + (M.from ?? SP[0]) * pr.h;
      R.m = { x: mx, y0, y1 };
      R.measureLine = S('path', { stroke: '#b8305f', 'stroke-width': 1.8 }, R.measure);
      R.measureCaps = S('path', { d: `M${mx - 6} ${y0} h12 M${mx - 6} ${y1} h12`, stroke: '#b8305f', 'stroke-width': 1.8 }, R.measure);
      R.measurePill = S('g', { opacity: 0 }, R.measure);
      const px = BESIDE ? mx - 12 : Math.max(mx - ml / 2 - 4, 20), py = (y0 + y1) / 2;
      tagShape(R.measurePill, px, py - 11, ml, 22, '#b8305f');
      S('text', { x: px + ml / 2, y: py + 4.6, 'text-anchor': 'middle', 'font-family': 'Figtree', 'font-weight': 850, 'font-size': 13, fill: '#fff' }, R.measurePill, M.text);
    } else {
      const my = pr.y + 4, x0 = pr.x + SP[0] * pr.w + 1, x1 = pr.x + SP[1] * pr.w - 1;
      R.m = { x0, x1, y: my };
      R.measureLine = S('path', { stroke: '#b8305f', 'stroke-width': 1.6 }, R.measure);
      S('path', { d: `M${x0} ${my - 6} v12 M${x1} ${my - 6} v12`, stroke: '#b8305f', 'stroke-width': 1.6 }, R.measure);
      R.measurePill = S('g', { opacity: 0 }, R.measure);
      tagShape(R.measurePill, (x0 + x1 - ml) / 2, my - 10, ml, 20, '#b8305f');
      S('text', { x: (x0 + x1) / 2, y: my + 4.4, 'text-anchor': 'middle', 'font-family': 'Figtree', 'font-weight': 850, 'font-size': 12.5, fill: '#fff' }, R.measurePill, M.text);
    }
    // the paper's own label, handwritten
    R.paperLabel = S('g', {}, svg);
    if (BESIDE) { // numbered sheets, so they can be counted at a glance
      R.sheetNums = [];
      for (let i = 0; i < SHEETS; i++) {
        const cx = PAPER.x + PAPER.w / 2, cy = TABLE_Y - PAPER.h * (i + 0.5);
        const g = S('g', { opacity: 0 }, R.paperLabel);
        S('text', { x: cx, y: cy + 10, 'text-anchor': 'middle', 'font-family': 'Fraunces', 'font-weight': 650, 'font-size': 34, fill: PAL.ink, style: 'font-variation-settings:"SOFT" 100,"WONK" 1' }, g, String(i + 1));
        if (i === 0) S('text', { x: cx, y: cy + 26, 'text-anchor': 'middle', 'font-family': 'Figtree', 'font-weight': 750, 'font-size': 8.4, fill: '#5f5373' }, g, 'printer paper');
        if (i === 0) S('text', { x: cx, y: cy + 36, 'text-anchor': 'middle', 'font-family': 'Figtree', 'font-weight': 700, 'font-size': 7.6, fill: '#5f5373' }, g, '8½ × 11 in');
        R.sheetNums.push(g);
      }
    } else {
      const clip = S('clipPath', { id: 'plc' }, svg); R.plClip = S('rect', { x: PAPER.x, y: PAPER.y + 8, width: 0, height: 40 }, clip);
      const pl = S('g', { 'clip-path': 'url(#plc)' }, R.paperLabel), fs = Math.min(17, PAPER.w / 12.9);
      S('text', { x: PAPER.x + PAPER.w / 2, y: PAPER.y + 31, 'text-anchor': 'middle', 'font-family': 'Fraunces', 'font-weight': 600, 'font-size': fs, fill: PAL.ink, transform: `rotate(-2 ${PAPER.x + PAPER.w / 2} ${PAPER.y + 30})`, style: 'font-variation-settings:"SOFT" 100,"WONK" 1' }, pl, 'a sheet of printer paper');
      S('text', { x: PAPER.x + PAPER.w / 2, y: PAPER.y + 45, 'text-anchor': 'middle', 'font-family': 'Figtree', 'font-weight': 700, 'font-size': 10.5, fill: '#5f5373', transform: `rotate(-2 ${PAPER.x + PAPER.w / 2} ${PAPER.y + 44})` }, pl, '8½ × 11 in');
    }
    // the ruler's highlight from 0 to the toy's width
    const onRuler = P.measure.dim === 'w' && pr.w <= 12.2 * PX; // the ruler only says what it can measure
    R.rulerHi = S('rect', { x: pr.x, y: 580, width: 0, height: 22, fill: '#ffc964', opacity: 0.55 }, svg);
    R.rulerEnd = S('g', { opacity: 0 }, svg);
    if (onRuler) S('path', { d: `M${pr.x + pr.w} 575 v31`, stroke: '#b8305f', 'stroke-width': 2 }, R.rulerEnd);
    R.onRuler = onRuler;
    // the photo credit, on the table beside the toy
    S('text', { x: BESIDE ? PAPER.x : Math.min(pr.x + pr.w + 6, 440), y: TABLE_Y + 15, 'font-family': 'Figtree', 'font-weight': 700, 'font-size': 8.6, fill: '#FFF3DF', opacity: 0.9, style: 'paint-order:stroke', stroke: 'rgba(40,20,10,.55)', 'stroke-width': 2 }, svg, `Photo: ${p.maker}`);
    // the gift tag of the punch line
    const pu = P.punch, gx = BESIDE ? pr.x + pr.w / 2 - 100 : 174, gy = BESIDE ? 92 : Math.max(96, Math.min(PAPER.y + 66, pr.top - 78)), top = BESIDE ? 38 : gy - 60;
    R.tag = S('g', { opacity: 0 }, svg);
    R.tagInner = S('g', {}, R.tag);
    S('path', { d: `M${gx + 66} ${top} L${gx + 18} ${gy + 30}`, stroke: '#9a7a52', 'stroke-width': 1.1, fill: 'none' }, R.tagInner);
    S('path', { d: `M${gx + 20} ${gy + 8} H${gx + 182} V${gy + 72} H${gx + 20} L${gx + 4} ${gy + 40} Z`, fill: '#e8d1a4', stroke: '#b99561', 'stroke-width': 1 }, R.tagInner);
    S('circle', { cx: gx + 18, cy: gy + 30, r: 3.2, fill: '#fbfaf5', stroke: '#b99561', 'stroke-width': 1 }, R.tagInner);
    const fit = (txt, max, size) => Math.min(size, max / (txt.length * 0.53));
    if (pu.struck) S('text', { x: gx + 104, y: gy + 33, 'text-anchor': 'middle', 'font-family': 'Fraunces', 'font-weight': 600, 'font-size': fit(pu.struck, 138, 17), fill: PAL.ink }, R.tagInner, pu.struck);
    R.strike = S('path', { d: `M${gx + 36} ${gy + 28} L${gx + 172} ${gy + 26}`, stroke: '#d1284f', 'stroke-width': 2.6, 'stroke-linecap': 'round' }, R.tagInner);
    R.strikeLen = 137; R.strike.setAttribute('stroke-dasharray', R.strikeLen); R.strike.setAttribute('stroke-dashoffset', R.strikeLen);
    const wy = pu.struck ? 62 : 48, wclip = S('clipPath', { id: 'wcl' }, svg); R.wClip = S('rect', { x: gx + 20, y: gy + wy - 24, width: 0, height: 36 }, wclip);
    const wg = S('g', { 'clip-path': 'url(#wcl)' }, R.tagInner);
    S('text', { x: gx + 106, y: gy + wy, 'text-anchor': 'middle', 'font-family': 'Fraunces', 'font-weight': 700, 'font-size': fit(pu.written, 146, 22), fill: '#b8305f', style: 'font-variation-settings:"SOFT" 100,"WONK" 1', transform: `rotate(-3 ${gx + 104} ${gy + wy - 4})` }, wg, pu.written);
    R.tagPivot = [gx + 66, top]; R.tagBox = { x: gx + 93, y: gy + 40 };
  }

  // ------------------------------------------------------------------ screen-space type
  function buildUI(stage) {
    const ui = D('layer', stage); R.ui = ui;
    if (C.open === 'title') {
      const t = P.titles.youtube;
      R.title = D('title', ui, `<span class="roomplate">ROOM ${ROOM}</span><h1>${esc(t.title)}</h1><div class="chip">${esc(t.chip)}</div>`);
      R.title.style.top = '46px';
      const h1 = R.title.querySelector('h1'); if (t.title.length > 17) h1.style.fontSize = (t.title.length > 34 ? 47 : 53) + 'px';
    } else {
      const hk = P.titles.tiktok.hook;
      R.hook = D('hook', ui, hk.map((s, i) => `<span class="${i === hk.length - 1 ? 'hl' : ''}">${esc(s)}</span>`).join(''));
      R.hook.style.top = '118px';
      R.hookSpans = [...R.hook.children];
    }
    const nl = String(P.subject).split('\n'), longest = Math.max(...nl.map((x) => x.length));
    R.bigname = D('bigname', ui, nl.map(esc).join('<br>'));
    const nf = Math.min(112, Math.floor(880 / longest));
    Object.assign(R.bigname.style, { fontSize: nf + 'px', lineHeight: 1.0, top: 480 - (nf * nl.length) / 2 - 12 + 'px' });
    R.caps = D('caps', ui); R.caps.style.top = C.caption_y + 'px';
    R.endcard = D('endcard', ui);
    R.endcard.style.top = (C.name === 'tiktok' ? 476 : 494) + 'px';
    const cl = T.closing[0].text, ci = cl.indexOf(',');
    R.endline = D('endline', R.endcard, ci > 0 ? `${esc(cl.slice(0, ci + 1))}<br>${esc(cl.slice(ci + 1).trim())}` : esc(cl));
    R.wordmark = D('wordmark', R.endcard, `${esc(T.end_card.wordmark[0])}<b>${esc(T.end_card.wordmark[1])}</b>`);
    // the address, typed as it is said: the name and its .com together (the founder, 2026-12-12)
    R.search = D('search', R.endcard, `<span class="q"></span><span class="caret"></span>`);
    R.q = R.search.querySelector('.q'); R.caret = R.search.querySelector('.caret');
    R.fine = D('fine', R.endcard, esc(`Photo: ${P.product.maker}. ${T.fine}`));
    R.focus = D('', stage); R.focus.id = 'focus';
    R.flare = D('', stage); R.flare.id = 'flare';
    R.vignette = D('', stage); R.vignette.id = 'vignette';
    // film grain: four noise tiles, one per frame in turn
    R.grain = D('', stage); R.grain.id = 'grain';
    R.grainUrls = [];
    for (let k = 0; k < 4; k++) {
      const c = document.createElement('canvas'); c.width = 270; c.height = 480;
      const g = c.getContext('2d'), d = g.createImageData(270, 480), rr = rand(100 + k);
      for (let i = 0; i < d.data.length; i += 4) { const v = 128 + (rr() - 0.5) * 255; d.data[i] = d.data[i + 1] = d.data[i + 2] = v; d.data[i + 3] = 255; }
      g.putImageData(d, 0, 0); R.grainUrls.push(c.toDataURL());
    }
    R.grain.style.backgroundSize = '540px 960px';
    // captions: chunks of the spoken words, the current word lit
    R.chunks = [];
    const capLines = ['hook', 'who', 'size', 'fact', 'punch'].filter((id) => L[id] && !(id === 'hook' && C.open === 'hook'));
    for (const id of capLines) {
      const ln = L[id], ws = ln.words.map((w) => ({ ...w, s: w.s + ln.start, e: w.e + ln.start }));
      const tokens = ln.text.split(/\s+/);
      // map spoken word timings back onto the written words (punctuation kept), in order, tolerant of split tokens
      const nz = (s) => s.toLowerCase().replace(/[^a-z0-9]/g, '');
      let j = 0;
      const written = tokens.map((tok) => {
        const k = nz(tok);
        let m = j;
        while (m < ws.length && !(nz(ws[m].w) && (k.startsWith(nz(ws[m].w)) || nz(ws[m].w).startsWith(k)))) m++;
        if (m >= ws.length) return { t: tok, s: null, e: null };
        let e = ws[m].e, n = m + 1;
        while (n < ws.length && k.length > nz(ws.slice(m, n).map((x) => x.w).join('')).length && k.startsWith(nz(ws.slice(m, n + 1).map((x) => x.w).join('')))) { e = ws[n].e; n++; }
        j = n;
        return { t: tok, s: ws[m].s, e };
      });
      written.forEach((w, i) => {
        if (w.s == null) { const p = written[i - 1]; w.s = p ? p.e : ln.start; w.e = w.s + 0.2; }
      });
      let cur = [];
      const brk = (i) => {
        const w = written[i], len = cur.map((x) => x.t).join(' ').length, rest = written.slice(i + 1).map((x) => x.t).join(' ');
        if (i === written.length - 1) return true;
        if (/[.,?!:;]$/.test(w.t) && cur.length >= 2) return true;
        if (written.length - 1 - i <= 2 && len + 1 + rest.length <= 44) return false; // no orphan word at the end of a line
        return cur.length >= 7 || len > 32;
      };
      written.forEach((w, i) => {
        cur.push(w);
        if (brk(i)) { R.chunks.push({ words: cur, line: id }); cur = []; }
      });
    }
    R.chunks.forEach((c, i) => { c.s = c.words[0].s - 0.06; const nx = R.chunks[i + 1]; c.e = nx && nx.line === c.line ? nx.words[0].s - 0.06 : L[c.line].end + 0.3; });
  }

  // ------------------------------------------------------------------ load and seek
  window.load = async (timeline) => {
    TL = timeline; P = timeline.piece; T = timeline.template; C = timeline.cut; EV = timeline.ev; L = timeline.lines;
    PAL = T.palette; ROOM = P.room; SKY = T.skies[(ROOM - 1) % T.skies.length]; SIDE = [1, -1, -1, 1][(ROOM - 1) % 4]; ROOMWALL = T.room_walls[(ROOM - 1) % T.room_walls.length];
    HOUSE = T.houses[Math.floor((ROOM - 1) / T.house.rooms) % T.houses.length]; CUT_SRC = '/photo.png';
    const im = new Image(); im.src = CUT_SRC; await im.decode();
    img.toy = { w: im.naturalWidth, h: im.naturalHeight }; layout();
    await document.fonts.load('650 40px Fraunces'); await document.fonts.load('800 20px Figtree'); await document.fonts.ready;
    const stage = document.getElementById('stage');
    buildExterior(stage); buildInterior(stage); buildUI(stage);
    await Promise.all([...document.images].map((i) => (i.complete ? null : i.decode().catch(() => null))));
    return TL.duration;
  };

  window.seek = async (t) => {
    const pace = C.pace, inside = t >= EV.to_int && t < EV.to_ext;
    R.ext.style.display = inside ? 'none' : 'block';
    R.int.style.display = inside ? 'block' : 'none';
    const fl = Math.max(bump(t, EV.to_int, 0.55 * pace + 0.15, 0.55), bump(t, EV.to_ext, 0.35, 0.6));
    R.flare.style.opacity = fl.toFixed(3);
    if (!inside) drawExterior(t); else drawInterior(t);
    drawUI(t);
    const fi = Math.floor(t * 30);
    R.grain.style.backgroundImage = `url(${R.grainUrls[fi % 4]})`;
    R.grain.style.backgroundPosition = `${(fi * 37) % 50}px ${(fi * 53) % 70}px`;
    await new Promise((r) => requestAnimationFrame(() => r()));
  };

  function drawExterior(t) {
    const before = t < EV.to_int, pace = C.pace;
    const b = ROOMBOX(ROOM), rc = [b.x + b.w / 2, b.y + b.h / 2];
    let keys;
    if (before) {
      const k0 = C.open === 'title' ? [0, 270 + SIDE * 30, 484, 0.655] : [0, 226, 470, 1.45];
      const k1 = C.open === 'title' ? [EV.door_open * 0.8, 270 + SIDE * 30, 486, 0.675, E.sine] : [0.01, 226, 470, 1.45];
      keys = mono([k0, k1, [EV.door_open + 0.7 * pace, rc[0], rc[1] + 10, 2.0], [EV.name_in, rc[0], rc[1] + 6, 2.3, E.sine], [EV.to_int, rc[0], rc[1] - 2, 12, E.in]]);
    } else {
      const s1 = 0.5, cy = 150 + (480 - (C.name === 'tiktok' ? 92 : 104)) / s1;
      keys = mono([[EV.to_ext, rc[0], rc[1], 3.6], [EV.to_ext + 1.45 * pace, 270 - SIDE * 150, cy, s1, E.out], [EV.end, 270 - SIDE * 144, cy - 8, s1 * 1.02, E.sine]]);
    }
    setCam(R.extWorld, camAt(keys, t));
    // doors
    const o = before ? E.io(seg(t, EV.door_open, EV.door_open + EV.door_dur)) : 1;
    const ang = o * 112;
    R.leafL.style.transform = `rotateY(${-ang}deg)`;
    R.leafR.style.transform = `rotateY(${ang}deg)`;
    const lit = before ? o : 0.6 + 0.4 * E.out(seg(t, EV.room_lit, EV.room_lit + 0.5));
    R.spill.style.opacity = (0.95 * lit).toFixed(3);
    R.plateGlow.setAttribute('opacity', (before ? 0.35 * o : 0.9 * E.out(seg(t, EV.room_lit, EV.room_lit + 0.4))).toFixed(3));
    // stars, garland, smoke
    for (const [s, ph, sp] of R.stars) s.setAttribute('opacity', (0.55 + 0.45 * Math.sin(t * sp + ph)).toFixed(2));
    for (const [h, ph] of R.garland) h.setAttribute('opacity', (0.55 + 0.45 * Math.sin(t * 2.2 + ph)).toFixed(2));
    R.puffs.forEach((c, i) => {
      const k = ((t * 0.32 + i / R.puffs.length) % 1);
      c.setAttribute('cx', (399 + k * 26 + Math.sin(k * 6 + i) * 6).toFixed(1));
      c.setAttribute('cy', (166 - k * 110).toFixed(1));
      c.setAttribute('r', (6 + k * 16).toFixed(1));
      c.setAttribute('opacity', (0.42 * (1 - k) * Math.min(1, k * 6)).toFixed(3));
    });
    // falling snow, in screen space
    const g = R.snowC; g.clearRect(0, 0, W, H);
    for (const f of R.flakes) {
      const y = ((f.y + t * f.v) % (H + 40)) - 20, x = f.x + Math.sin(t * f.f + f.p) * f.a;
      g.fillStyle = `rgba(255,255,255,${f.o})`; g.beginPath(); g.arc(x, y, f.r, 0, 7); g.fill();
    }
  }

  function drawInterior(t) {
    const pace = C.pace, pr = productRect(), isCal = P.fact.kind === 'calendar';
    const span = BESIDE ? [pr.x - 30, PAPER.x + PAPER.w + 8] : [Math.min(pr.x, PAPER.x), Math.max(pr.x + pr.w, PAPER.x + PAPER.w)];
    const near = Math.min(1.42, 500 / (span[1] - span[0]));
    const tc = [(span[0] + span[1]) / 2, BESIDE ? 400 : Math.min(448, pr.y + pr.h * 0.42)];
    const bh = isCal ? 0 : R.board.offsetHeight, dz = isCal ? 2.1 : Math.min(2.62, 520 / bh);
    const dev = isCal ? [CAL.x + CAL.w / 2, CAL.y + CAL.h / 2 + 30] : [BOARD.x + BOARD.w / 2, BOARD.y + bh / 2 + 78 / dz];
    const end = BESIDE ? [pr.x + pr.w / 2 + 20, 372, 1.18] : [270, Math.min(474, R.tagBox.y + 150), Math.min(1.6, 1.6)];
    const keys = mono([
      [EV.to_int, 270, 428, 1.32], [EV.to_int + 1.3 * pace, 270, BESIDE ? 400 : 432, BESIDE ? 1.06 : 1.14, E.out],
      [L.size.start, 270, BESIDE ? 398 : 432, BESIDE ? 1.07 : 1.15], [EV.ruler + 0.4, tc[0], tc[1] - 6, near * 0.96],
      [EV.pan, tc[0], tc[1] - 8, near], [EV.pan + 0.75 * pace, dev[0], dev[1], dz],
      [EV.back_toy, dev[0], dev[1] + 2, dz * 1.02], [EV.back_toy + 0.75 * pace, ...end], [EV.to_ext, end[0], end[1] - 2, end[2] * 1.05, E.sine],
    ]);
    setCam(R.intWorld, camAt(keys, t));
    // through the window
    const gg = R.glass; gg.clearRect(0, 0, GLASS.w, GLASS.h); gg.drawImage(R.nightImg, 0, 0, GLASS.w, GLASS.h);
    gg.fillStyle = 'rgba(255,255,255,.85)';
    for (const f of R.wflakes) { const y = ((f.y + t * f.v) % (GLASS.h + 10)) - 5, x = f.x + Math.sin(t * f.f + f.p) * f.a; gg.beginPath(); gg.arc(x, y, f.r, 0, 7); gg.fill(); }
    // string lights and steam
    const g = R.fx; g.clearRect(0, 0, W, H);
    const cols = ['#ffd27a', '#ff8fa6', '#8fe3cc', '#9cc6ff', '#ffb37a', '#c9a8ff', '#ffd27a'];
    for (let i = 0; i < 7; i++) {
      const x = 16 + i * 25, y = 52 + 18 * (1 - Math.pow((x - 88) / 82, 2)) + 6, tw = 0.65 + 0.35 * Math.sin(t * 2.4 + i * 1.9);
      const gr = g.createRadialGradient(x, y, 0, x, y, 26); gr.addColorStop(0, `rgba(255,236,190,${0.55 * tw})`); gr.addColorStop(1, 'rgba(255,220,150,0)');
      g.fillStyle = gr; g.beginPath(); g.arc(x, y, 26, 0, 7); g.fill();
      g.fillStyle = cols[i]; g.beginPath(); g.ellipse(x, y, 3.2, 4.6, 0, 0, 7); g.fill();
      g.fillStyle = 'rgba(255,255,255,.7)'; g.beginPath(); g.arc(x - 1, y - 1.5, 1.1, 0, 7); g.fill();
    }
    g.lineCap = 'round';
    for (let i = 0; i < 3; i++) {
      g.beginPath();
      for (let k = 0; k <= 20; k++) {
        const m = R.mug, yy = m.y - k * 4.4 * m.k, x = m.x + (i - 1) * 14 * m.k + Math.sin(yy * 0.06 + t * 1.7 + i * 2.1) * (2 + k * 0.45) * m.k;
        k ? g.lineTo(x, yy) : g.moveTo(x, yy);
      }
      const gr = g.createLinearGradient(0, R.mug.y, 0, R.mug.y - 88 * R.mug.k); gr.addColorStop(0, 'rgba(255,255,255,.22)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
      g.strokeStyle = gr; g.lineWidth = 5 * R.mug.k; g.stroke();
    }
    // the name card drops in and swings to rest
    const kc = seg(t, EV.card_in, EV.card_in + 1.6);
    const rot = -2.2 + 9 * Math.exp(-kc * 4.5) * Math.cos(kc * 15) * (kc > 0 ? 1 : 0);
    R.card.style.opacity = E.out(seg(t, EV.card_in, EV.card_in + 0.22)).toFixed(3);
    R.card.style.transform = `translateY(${(-26 * (1 - E.out(seg(t, EV.card_in, EV.card_in + 0.3)))).toFixed(2)}px) rotate(${rot.toFixed(2)}deg)`;
    // labels on the two houses
    if (BESIDE) R.card.style.opacity = (Number(R.card.style.opacity) * (1 - seg(t, EV.pan + 0.2, EV.pan + 0.6))).toFixed(3); // the tag hangs in its place
    const away = 1 - seg(t, EV.pan, EV.pan + 0.3);
    R.labels.forEach((lb, i) => {
      const t0 = EV.labels[i];
      lb.g.setAttribute('opacity', (seg(t, t0, t0 + 0.12) * away).toFixed(3));
      lb.path.setAttribute('stroke-dashoffset', (lb.len * (1 - E.out(seg(t, t0 + 0.12, t0 + 0.45)))).toFixed(2));
      lb.dot.setAttribute('opacity', seg(t, t0 + 0.4, t0 + 0.5).toFixed(2));
      const s = E.back(seg(t, t0, t0 + 0.32));
      lb.inner.setAttribute('transform', `scale(${Math.max(0.01, s).toFixed(3)})`);
      if (lb.ribbon) {
        const sr = E.back(seg(t, EV.only, EV.only + 0.3));
        lb.ribbon.setAttribute('opacity', seg(t, EV.only, EV.only + 0.1).toFixed(2));
        lb.ribbon.setAttribute('transform', `translate(0 ${(-6 * (1 - sr)).toFixed(2)})`);
      }
    });
    // the measure: the ruler fills to the toy's width, the paper is labelled
    const km = E.io(seg(t, EV.ruler, EV.ruler + EV.ruler_dur));
    const fadeBack = 1 - seg(t, EV.back_toy, EV.back_toy + 0.4);
    R.rulerHi.setAttribute('width', (R.onRuler ? pr.w * km : 0).toFixed(2));
    R.rulerHi.setAttribute('opacity', (0.55 * seg(t, EV.ruler, EV.ruler + 0.1) * fadeBack).toFixed(3));
    R.rulerEnd.setAttribute('opacity', (seg(t, EV.ruler + EV.ruler_dur - 0.1, EV.ruler + EV.ruler_dur) * fadeBack).toFixed(2));
    R.measure.setAttribute('opacity', (seg(t, EV.ruler, EV.ruler + 0.15) * fadeBack).toFixed(3));
    if (P.measure.dim === 'h') R.measureLine.setAttribute('d', `M${R.m.x} ${R.m.y0} V${R.m.y0 + (R.m.y1 - R.m.y0) * km}`);
    else { const mid = (R.m.x0 + R.m.x1) / 2, half = (R.m.x1 - R.m.x0) / 2; R.measureLine.setAttribute('d', `M${mid - half * km} ${R.m.y} H${mid + half * km}`); }
    R.measurePill.setAttribute('opacity', seg(t, EV.ruler + EV.ruler_dur - 0.15, EV.ruler + EV.ruler_dur + 0.05).toFixed(2));
    if (BESIDE) R.sheetNums.forEach((g, i) => { const t0 = EV.paper_label + i * 0.28; g.setAttribute('opacity', E.out(seg(t, t0, t0 + 0.2)).toFixed(3)); });
    else {
      R.plClip.setAttribute('width', (PAPER.w * E.io(seg(t, EV.paper_label, EV.paper_label + 0.55))).toFixed(2));
      R.paperLabel.setAttribute('opacity', R.tagBox.y < PAPER.y + 96 ? (1 - seg(t, EV.tag_in - 0.3, EV.tag_in)).toFixed(3) : 1);
    }
    if (isCal) {
      // the calendar: the top page flips over, the day is circled
      const kf = seg(t, EV.cal_flip, EV.cal_flip + 0.5);
      const sy = Math.cos(E.io(kf) * Math.PI * 0.94);
      R.dec.setAttribute('transform', `translate(0 ${CAL.y}) scale(1 ${sy.toFixed(4)}) translate(0 ${-CAL.y})`);
      R.decFront.setAttribute('opacity', sy > 0 ? 1 : 0);
      R.decBack.setAttribute('opacity', sy > 0 ? 0 : 1);
      R.dec.setAttribute('opacity', (1 - seg(t, EV.cal_flip + 0.5, EV.cal_flip + 0.8)).toFixed(3));
      R.circle.setAttribute('stroke-dashoffset', (R.circleLen * (1 - E.io(seg(t, EV.cal_circle, EV.cal_circle + 0.45)))).toFixed(2));
      R.calNote.setAttribute('opacity', seg(t, EV.cal_circle + 0.15, EV.cal_circle + 0.45).toFixed(2));
    } else drawBoard(t);
    // the gift tag swings in; Christmas is struck, New Year is written
    const kt = seg(t, EV.tag_in, EV.tag_in + 1.4);
    const trot = 14 * Math.exp(-kt * 4) * Math.cos(kt * 13) * (kt > 0 ? 1 : 0) - 2;
    R.tag.setAttribute('opacity', seg(t, EV.tag_in, EV.tag_in + 0.15).toFixed(2));
    R.tagInner.setAttribute('transform', `rotate(${trot.toFixed(2)} ${R.tagPivot[0]} ${R.tagPivot[1]})`);
    R.strike.setAttribute('stroke-dashoffset', (P.punch.struck ? R.strikeLen * (1 - E.io(seg(t, EV.strike, EV.strike + 0.35))) : R.strikeLen).toFixed(2));
    R.strike.setAttribute('opacity', P.punch.struck && t >= EV.strike ? 1 : 0);
    R.wClip.setAttribute('width', (170 * E.io(seg(t, EV.write, EV.write + 0.6))).toFixed(2));
  }

  function drawUI(t) {
    const pace = C.pace;
    if (R.title) {
      const k = seg(t, EV.door_open + 0.35, EV.door_open + 0.95);
      R.title.style.opacity = (1 - k).toFixed(3);
      R.title.style.transform = `translateY(${(-24 * E.in(k)).toFixed(2)}px)`;
    }
    if (R.hook) {
      const out = seg(t, EV.name_in - 0.2, EV.name_in + 0.05);
      R.hookSpans.forEach((s, i) => {
        const k = E.back(seg(t, i * 0.06 - 0.06, i * 0.06 + 0.16));
        s.style.transform = `scale(${(0.9 + 0.1 * k).toFixed(3)})`;
      });
      R.hook.style.opacity = (1 - out).toFixed(3);
    }
    // the name, over the open door
    const kn = seg(t, EV.name_in - 0.05, EV.name_in + 0.3);
    R.bigname.style.opacity = (E.out(kn) * (1 - seg(t, EV.to_int + 0.05, EV.to_int + 0.35))).toFixed(3);
    R.bigname.style.transform = `scale(${(0.82 + 0.18 * E.back(kn) + 0.06 * seg(t, EV.name_in, EV.to_int)).toFixed(4)})`;
    R.bigname.style.textShadow = '0 0 30px rgba(255,246,220,.95), 0 0 60px rgba(255,230,170,.8)';
    // captions
    let html = '';
    for (const c of R.chunks) {
      if (t >= c.s && t < c.e) {
        let cur = -1;
        c.words.forEach((w, k) => { if (t >= w.s - 0.03) cur = k; });
        if (cur >= 0 && t > Math.max(c.words[cur].e, c.words[cur].s + 0.15) + 0.12) cur = -1; // a pause: nothing lit
        html = c.words.map((w, k) => `<span class="w${k === cur ? ' on' : ''}">${esc(w.t)}</span>`).join(' ');
        break;
      }
    }
    if (R.caps._h !== html) { R.caps.innerHTML = html; R.caps._h = html; }
    // the end: the line, the search, the name, on one card
    const ke = seg(t, EV.to_ext + 0.95 * pace, EV.to_ext + 1.4 * pace);
    R.endcard.style.opacity = E.out(ke).toFixed(3);
    R.endcard.style.transform = `translateY(${(18 * (1 - E.out(ke))).toFixed(2)}px)`;
    const ks = seg(t, EV.brand_type - 0.3, EV.brand_type);
    R.search.style.opacity = E.out(ks).toFixed(3);
    R.search.style.transform = `translateY(${(12 * (1 - E.out(ks))).toFixed(2)}px)`;
    const q = T.end_card.search, nq = Math.round(q.length * seg(t, EV.brand_type, EV.brand_type + 0.85 * pace));
    const dot = q.lastIndexOf('.'); // the .com in the brand's colour
    if (R.q.textContent !== q.slice(0, nq)) R.q.innerHTML = `${esc(q.slice(0, Math.min(nq, dot)))}<b>${esc(q.slice(dot, Math.max(nq, dot)))}</b>`;
    R.caret.style.opacity = nq < q.length ? 1 : 0;
    const kw = seg(t, EV.brand_mark, EV.brand_mark + 0.35);
    R.wordmark.style.opacity = E.out(kw).toFixed(3);
    R.wordmark.style.transform = `scale(${(0.92 + 0.08 * E.back(kw)).toFixed(4)})`;
    R.fine.style.opacity = (0.85 * seg(t, EV.brand_mark + 0.25, EV.brand_mark + 0.6)).toFixed(3);
    // the room dims around the calendar while it is read
    R.focus.style.opacity = (seg(t, EV.pan + 0.3 * pace, EV.pan + 0.8 * pace) * (1 - seg(t, EV.back_toy - 0.05, EV.back_toy + 0.35))).toFixed(3);
  }
})();
