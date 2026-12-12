#!/usr/bin/env node
// Draws the scene frame by frame in headless Chrome over the DevTools protocol (no library) and writes JPEGs.
// Seeded from the 2026-12-11 mockups' harness. The scene page exposes window.load(timeline) -> seconds and window.seek(t) -> Promise;
// frame i is t = i / fps, so a render is deterministic. Software rendering by default (--gpu 1 to use the GPU): the format is
// flat 2D art plus one photo, and the 3090 is left to the jobs that need it.
//   node render.mjs --root <this folder> --scene scene/index.html --timeline <timeline.json> --photo <cutout.png> --out <dir> [--fps 30] [--times 1,5,9] [--shard 0/4] [--gpu 1]
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import { spawn } from 'node:child_process';

const args = {};
for (let i = 2; i < process.argv.length; i += 2) args[process.argv[i].slice(2)] = process.argv[i + 1];
const ROOT = path.resolve(args.root);
const out = path.resolve(args.out);
const FPS = Number(args.fps ?? 30);
const GPU = args.gpu === '1';
const CHROME = args.chrome ?? 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const timeline = JSON.parse(fs.readFileSync(args.timeline, 'utf8'));

fs.mkdirSync(out, { recursive: true });

const TYPES = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json', '.ttf': 'font/ttf', '.woff2': 'font/woff2', '.png': 'image/png', '.jpg': 'image/jpeg', '.svg': 'image/svg+xml' };
const server = http.createServer((req, res) => {
  const url = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  const p = url === '/photo.png' ? path.resolve(args.photo) : path.join(ROOT, url);
  if ((url !== '/photo.png' && !p.startsWith(ROOT)) || !fs.existsSync(p) || fs.statSync(p).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': TYPES[path.extname(p)] ?? 'application/octet-stream' });
  fs.createReadStream(p).pipe(res);
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const base = `http://127.0.0.1:${server.address().port}`;

const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'elr-render-'));
const flags = ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--window-size=540,960', '--hide-scrollbars',
  '--mute-audio', '--no-first-run', '--no-default-browser-check', '--force-color-profile=srgb', '--font-render-hinting=none'];
flags.push(...(GPU ? ['--enable-gpu', '--use-angle=d3d11', '--ignore-gpu-blocklist'] : ['--disable-gpu', '--disable-gpu-compositing']));
const chrome = spawn(CHROME, [...flags, 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
let chromeErr = '';
chrome.stderr.on('data', (d) => { chromeErr = (chromeErr + d).slice(-3000); });

let ws, id = 0;
const pending = new Map();
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const msg = { id: ++id, method, params };
  pending.set(msg.id, { resolve, reject, method });
  ws.send(JSON.stringify(msg));
});
const evaluate = async (expression) => {
  const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  return r.result?.value;
};

async function main() {
  const portFile = path.join(profile, 'DevToolsActivePort');
  let port = ''; // Chrome holds the file while it writes it: a locked or half-written file is read again (EBUSY, 2026-12-12)
  for (let i = 0; i < 600 && !port; i++) { try { port = fs.readFileSync(portFile, 'utf8').split('\n')[0].trim(); } catch { /* not yet */ } if (!port) await sleep(100); }
  if (!port) throw new Error('Chrome never opened its port');
  let target;
  for (let i = 0; i < 50 && !target; i++) {
    target = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === 'page');
    if (!target) await sleep(100);
  }
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
  const logs = [];
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    if (m.method === 'Runtime.consoleAPICalled') logs.push(m.params.args.map((a) => a.value ?? a.description).join(' '));
    if (m.method === 'Runtime.exceptionThrown') logs.push('EXC ' + (m.params.exceptionDetails.exception?.description ?? m.params.exceptionDetails.text));
    if (m.id && pending.has(m.id)) {
      const p = pending.get(m.id);
      pending.delete(m.id);
      m.error ? p.reject(new Error(`${p.method}: ${m.error.message}`)) : p.resolve(m.result);
    }
  };
  await send('Page.enable');
  await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 540, height: 960, deviceScaleFactor: 2, mobile: false });
  await send('Page.navigate', { url: `${base}/${args.scene}` });
  let ready = false;
  for (let i = 0; i < 300 && !ready; i++) {
    ready = await evaluate('typeof window.load === "function"').catch(() => false);
    if (!ready) await sleep(100);
  }
  if (!ready) throw new Error(`scene never exposed window.load. Console: ${logs.join(' | ')}`);
  const seconds = await evaluate(`window.load(${JSON.stringify(timeline)})`);
  const [shard, shards] = String(args.shard ?? '0/1').split('/').map(Number); // several Chromes share one render: each draws every n-th frame
  const times = args.times ? String(args.times).split(',').map(Number) : Array.from({ length: Math.ceil(seconds * FPS) }, (_, i) => i / FPS);
  const t0 = Date.now();
  for (let i = shard; i < times.length; i += shards) {
    await evaluate(`window.seek(${times[i].toFixed(4)})`);
    const shot = await send('Page.captureScreenshot', { format: 'jpeg', quality: 93, captureBeyondViewport: false });
    fs.writeFileSync(path.join(out, `f${String(i).padStart(5, '0')}.jpg`), Buffer.from(shot.data, 'base64'));
  }
  console.log(JSON.stringify({ frames: times.length, seconds, render_s: (Date.now() - t0) / 1000, gpu: GPU, logs: logs.slice(-8) }));
}

main()
  .catch((e) => { console.error(`render: ${e.message}\nchrome: ${chromeErr.slice(-600)}`); process.exitCode = 1; })
  .finally(() => {
    try { ws?.close(); } catch {}
    chrome.kill();
    server.close();
    setTimeout(() => (() => { try { fs.rmSync(profile, { recursive: true, force: true, maxRetries: 8, retryDelay: 150 }); } catch { /* Windows still holds it: the temp folder is cleaned later, the frames are done */ } })(), 1500);
  });
