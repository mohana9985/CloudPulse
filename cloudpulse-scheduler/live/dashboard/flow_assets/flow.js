// CloudPulse "Live flow" view: queue -> scheduler -> workers -> done, animated from the
// coordinator's / gateway's real decision log. Python sends a fresh snapshot every refresh;
// this script keeps its state on the root element so dots keep moving between snapshots.

const SVG_NS = "http://www.w3.org/2000/svg";
const W = 1000;
const ROW_H = 92;
const TOP = 46;
const MAX_DOTS_PER_UPDATE = 40;
const WORKER_COLORS = ["#3b82f6", "#a855f7", "#14b8a6", "#f97316", "#ec4899", "#84cc16"];
const STATE_COLORS = { ok: "#22a06b", warn: "#e2a400", down: "#e5484d" };

function el(tag, attrs = {}, parent = null) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (parent) parent.appendChild(node);
  return node;
}

function html(tag, cls, parent, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  if (parent) parent.appendChild(node);
  return node;
}

function layout(n) {
  const height = TOP + Math.max(n, 1) * ROW_H + 10;
  const mid = TOP + (Math.max(n, 1) * ROW_H) / 2 - 6;
  return {
    height,
    queue: { x: 10, y: mid - 55, w: 220, h: 110, cx: 230, cy: mid },
    hub: { cx: 380, cy: mid, r: 46 },
    worker: (i) => ({ x: 560, y: TOP + i * ROW_H, w: 300, h: ROW_H - 16, cx: 560, cy: TOP + i * ROW_H + (ROW_H - 16) / 2 }),
    done: { x: 900, y: mid - 40, w: 82, h: 80, cx: 900, cy: mid },
  };
}

function setup(parent) {
  const root = html("div", "cpf-root", parent);
  const head = html("div", "cpf-head", root);
  const counters = html("div", "cpf-counters", head);
  const legend = html("div", "cpf-legend", head);
  legend.innerHTML =
    '<span><i class="cpf-dot" style="background:#64748b"></i>assigned (colour = chosen worker)</span>' +
    '<span><i class="cpf-dot" style="background:#22a06b"></i>finished</span>' +
    '<span><i class="cpf-dot" style="background:#e5484d"></i>failed / sent back to queue</span>';
  const svg = el("svg", { class: "cpf-svg", viewBox: `0 0 ${W} 300`, preserveAspectRatio: "xMidYMin meet" });
  root.appendChild(svg);
  const alerts = html("div", "cpf-alerts", root);
  const logWrap = html("div", "cpf-logwrap", root);
  html("div", "cpf-logtitle", logWrap, "Decision log - why each task went where it went (newest first)");
  const log = html("ol", "cpf-log", logWrap);
  const state = {
    svg, counters, log, alerts, alertItems: [], layer: null, dots: [], seenDecision: -1, seenDone: new Set(), seenEvent: new Set(),
    firstRender: true, raf: null, logItems: [], workerIndex: {}, data: null,
  };
  root.__cpf = state;
  return root;
}

function drawStatic(st, d) {
  const svg = st.svg;
  const L = layout(d.workers.length);
  svg.setAttribute("viewBox", `0 0 ${W} ${L.height}`);
  while (svg.firstChild) svg.removeChild(svg.firstChild);
  st.workerIndex = {};
  d.workers.forEach((w, i) => (st.workerIndex[w.id] = i));

  // links
  const links = el("g", { class: "cpf-links" }, svg);
  el("path", { d: `M${L.queue.cx},${L.queue.cy} L${L.hub.cx - L.hub.r},${L.hub.cy}`, class: "cpf-link" }, links);
  d.workers.forEach((w, i) => {
    const b = L.worker(i);
    el("path", { d: curve(L.hub.cx + L.hub.r, L.hub.cy, b.cx, b.cy), class: `cpf-link ${w.state === "down" ? "cpf-link-down" : ""}` }, links);
    el("path", { d: curve(b.x + b.w, b.cy, L.done.cx, L.done.cy), class: "cpf-link" }, links);
  });

  // queue
  const q = el("g", {}, svg);
  el("rect", { x: L.queue.x, y: L.queue.y, width: L.queue.w, height: L.queue.h, rx: 12, class: "cpf-box" }, q);
  el("text", { x: L.queue.x + 12, y: L.queue.y + 22, class: "cpf-title" }, q).textContent = d.queue_title;
  el("text", { x: L.queue.x + 12, y: L.queue.y + 58, class: "cpf-big" }, q).textContent = String(d.queue.count);
  el("text", { x: L.queue.x + 12, y: L.queue.y + 78, class: "cpf-sub" }, q).textContent = d.queue.caption;
  const shown = Math.min(d.queue.count, 24);
  for (let k = 0; k < shown; k++) {
    el("rect", { x: L.queue.x + 12 + (k % 12) * 12.5, y: L.queue.y + 86 + Math.floor(k / 12) * 10, width: 9, height: 7, rx: 2, class: "cpf-qtok" }, q);
  }

  // scheduler hub
  const h = el("g", {}, svg);
  el("circle", { cx: L.hub.cx, cy: L.hub.cy, r: L.hub.r, class: "cpf-hub" }, h);
  el("text", { x: L.hub.cx, y: L.hub.cy - 6, class: "cpf-hubtxt", "text-anchor": "middle" }, h).textContent = "Scheduler";
  el("text", { x: L.hub.cx, y: L.hub.cy + 12, class: "cpf-hubalg", "text-anchor": "middle" }, h).textContent = d.algorithm_short;
  el("text", { x: L.hub.cx, y: L.hub.cy + L.hub.r + 18, class: "cpf-sub", "text-anchor": "middle" }, h).textContent = d.algorithm;
  st.rateText = el("text", { x: L.hub.cx, y: L.hub.cy + L.hub.r + 34, class: "cpf-sub", "text-anchor": "middle" }, h);
  st.rateText.textContent = d.rate_caption || "";

  // workers
  d.workers.forEach((w, i) => {
    const b = L.worker(i);
    const g = el("g", { class: `cpf-worker cpf-${w.state}` }, svg);
    const color = WORKER_COLORS[i % WORKER_COLORS.length];
    el("rect", { x: b.x, y: b.y, width: b.w, height: b.h, rx: 12, class: "cpf-box cpf-wbox" }, g);
    el("rect", { x: b.x, y: b.y, width: 6, height: b.h, rx: 3, fill: color }, g);
    el("text", { x: b.x + 16, y: b.y + 22, class: "cpf-title" }, g).textContent = w.id;
    const pill = el("g", {}, g);
    el("rect", { x: b.x + 60, y: b.y + 9, width: 96, height: 18, rx: 9, fill: STATE_COLORS[w.state] || "#888", opacity: 0.18 }, pill);
    el("text", { x: b.x + 108, y: b.y + 22, "text-anchor": "middle", class: "cpf-pill", fill: STATE_COLORS[w.state] || "#888" }, pill).textContent = w.status;
    el("text", { x: b.x + b.w - 12, y: b.y + 22, "text-anchor": "end", class: "cpf-sub" }, g).textContent = w.caption;

    // slots: filled = in use, outlined = free; extra queued tasks as small tokens
    const sx = b.x + 16, sy = b.y + 34;
    const total = Math.max(1, w.slots_total);
    for (let k = 0; k < total; k++) {
      el("rect", { x: sx + k * 22, y: sy, width: 18, height: 16, rx: 4, class: k < w.slots_used ? "cpf-slot-on" : "cpf-slot", fill: k < w.slots_used ? color : "none", stroke: color }, g);
    }
    const qx = sx + total * 22 + 8;
    const qn = Math.min(w.queued, 12);
    for (let k = 0; k < qn; k++) el("rect", { x: qx + k * 9, y: sy + 4, width: 6, height: 8, rx: 1.5, fill: color, opacity: 0.45 }, g);
    if (w.queued > 0) el("text", { x: qx + qn * 9 + 4, y: sy + 13, class: "cpf-sub" }, g).textContent = `${w.queued} queued`;

    // CPU bar
    const by = b.y + 58;
    el("text", { x: sx, y: by + 9, class: "cpf-sub" }, g).textContent = "CPU";
    el("rect", { x: sx + 30, y: by, width: 120, height: 10, rx: 5, class: "cpf-barbg" }, g);
    const pct = w.cpu == null ? 0 : Math.max(0, Math.min(100, w.cpu));
    el("rect", { x: sx + 30, y: by, width: 1.2 * pct, height: 10, rx: 5, fill: pct > 85 ? "#e5484d" : pct > 60 ? "#e2a400" : "#22a06b" }, g);
    el("text", { x: sx + 156, y: by + 9, class: "cpf-sub" }, g).textContent = w.cpu == null ? "n/a" : `${w.cpu.toFixed(0)} %`;
    el("text", { x: b.x + b.w - 12, y: by + 9, "text-anchor": "end", class: "cpf-sub" }, g).textContent = `done ${w.completed}`;
    if (w.state === "down") {
      el("line", { x1: b.x + 8, y1: b.y + 8, x2: b.x + b.w - 8, y2: b.y + b.h - 8, class: "cpf-cross" }, g);
      el("line", { x1: b.x + b.w - 8, y1: b.y + 8, x2: b.x + 8, y2: b.y + b.h - 8, class: "cpf-cross" }, g);
    }
  });

  // done sink
  const s = el("g", {}, svg);
  el("rect", { x: L.done.x, y: L.done.y, width: L.done.w, height: L.done.h, rx: 12, class: "cpf-box" }, s);
  el("text", { x: L.done.x + 41, y: L.done.y + 22, "text-anchor": "middle", class: "cpf-title" }, s).textContent = "Done";
  el("text", { x: L.done.x + 41, y: L.done.y + 50, "text-anchor": "middle", class: "cpf-big cpf-ok" }, s).textContent = String(d.done.ok);
  el("text", { x: L.done.x + 41, y: L.done.y + 68, "text-anchor": "middle", class: "cpf-sub cpf-bad" }, s).textContent = d.done.failed ? `${d.done.failed} failed` : "0 failed";

  st.layer = el("g", { class: "cpf-dots" }, svg);
  st.layout = L;
  // keep in-flight dots on top of the redrawn diagram
  for (const dot of st.dots) st.layer.appendChild(dot.node);
}

function curve(x1, y1, x2, y2) {
  const mx = (x1 + x2) / 2;
  return `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`;
}

function bez(p, t) {
  // p = [x1,y1,x2,y2]; same cubic as curve()
  const [x1, y1, x2, y2] = p;
  const mx = (x1 + x2) / 2;
  const u = 1 - t;
  const x = u * u * u * x1 + 3 * u * u * t * mx + 3 * u * t * t * mx + t * t * t * x2;
  const y = u * u * u * y1 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t * t * t * y2;
  return [x, y];
}

function addDot(st, legs, color, delay, r = 5) {
  const node = el("circle", { r, fill: color, class: "cpf-movdot", opacity: 0 }, st.layer);
  const dur = 650 * legs.length;
  st.dots.push({ node, legs, start: performance.now() + delay, dur });
}

function tick(st) {
  const now = performance.now();
  st.dots = st.dots.filter((dot) => {
    const t = (now - dot.start) / dot.dur;
    if (t < 0) return true;
    if (t >= 1) { dot.node.remove(); return false; }
    const n = dot.legs.length;
    const leg = Math.min(n - 1, Math.floor(t * n));
    const [x, y] = bez(dot.legs[leg], t * n - leg);
    dot.node.setAttribute("cx", x);
    dot.node.setAttribute("cy", y);
    dot.node.setAttribute("opacity", t > 0.92 ? (1 - t) / 0.08 : 1);
    return true;
  });
  st.raf = st.dots.length && st.svg.isConnected ? requestAnimationFrame(() => tick(st)) : null;
}

function animate(st, d) {
  const L = st.layout;
  const spread = Math.max(400, (d.interval || 2) * 1000 * 0.85);
  const anims = [];

  const fresh = d.decisions.filter((x) => x.seq > st.seenDecision);
  if (d.decisions.length) st.seenDecision = Math.max(st.seenDecision, ...d.decisions.map((x) => x.seq));
  const freshDone = d.completions.filter((c) => !st.seenDone.has(c.key));
  d.completions.forEach((c) => st.seenDone.add(c.key));
  const freshEv = d.events.filter((e) => !st.seenEvent.has(e.key));
  d.events.forEach((e) => st.seenEvent.add(e.key));
  if (st.seenDone.size > 5000) st.seenDone = new Set(d.completions.map((c) => c.key));
  if (st.seenEvent.size > 2000) st.seenEvent = new Set(d.events.map((e) => e.key));

  // log entries (decisions + important events)
  const newLog = [];
  for (const x of fresh) newLog.push({ t: x.t, kind: "dec", worker: x.worker_id, text: x.text, reason: x.reason });
  st.alertItems = st.alertItems.concat(freshEv.filter((e) => !e.requeue || e.kind === "fail")).slice(-4);
  renderAlerts(st);
  for (const e of freshEv) newLog.push({ t: e.t, kind: e.kind, worker: e.worker_id, text: e.text, reason: "" });
  newLog.sort((a, b) => a.t - b.t);
  st.logItems = st.logItems.concat(newLog).slice(-40);
  renderLog(st, d);

  if (st.firstRender) { st.firstRender = false; return; }   // don't replay history on page load

  const pick = (arr) => (arr.length <= MAX_DOTS_PER_UPDATE ? arr : arr.filter((_, i) => i % Math.ceil(arr.length / MAX_DOTS_PER_UPDATE) === 0));
  pick(fresh).forEach((x, i, arr) => {
    const wi = st.workerIndex[x.worker_id];
    if (wi === undefined) return;
    const b = L.worker(wi);
    const legs = [[L.queue.cx, L.queue.cy, L.hub.cx, L.hub.cy], [L.hub.cx, L.hub.cy, b.cx, b.cy]];
    addDot(st, legs, WORKER_COLORS[wi % WORKER_COLORS.length], (i / Math.max(arr.length, 1)) * spread);
  });
  pick(freshDone).forEach((c, i, arr) => {
    const wi = st.workerIndex[c.worker_id];
    if (wi === undefined) return;
    const b = L.worker(wi);
    addDot(st, [[b.x + b.w, b.cy, L.done.cx, L.done.cy]], c.ok ? "#22a06b" : "#e5484d", (i / Math.max(arr.length, 1)) * spread, 4);
  });
  freshEv.filter((e) => e.requeue).slice(0, MAX_DOTS_PER_UPDATE).forEach((e, i) => {
    const wi = st.workerIndex[e.worker_id];
    if (wi === undefined) return;
    const b = L.worker(wi);
    addDot(st, [[b.cx, b.cy, L.hub.cx, L.hub.cy], [L.hub.cx, L.hub.cy, L.queue.cx, L.queue.cy]], "#e5484d", i * 60, 6);
  });
  if (st.dots.length && !st.raf) st.raf = requestAnimationFrame(() => tick(st));
}

function renderLog(st, d) {
  const log = st.log;
  log.innerHTML = "";
  const items = st.logItems.slice().reverse().slice(0, 14);
  if (!items.length) {
    html("li", "cpf-empty", log, "Waiting for work - start a workload in the sidebar.");
    return;
  }
  for (const it of items) {
    const li = html("li", `cpf-li cpf-li-${it.kind}`, log);
    const wi = st.workerIndex[it.worker];
    html("span", "cpf-t", li, `${it.t.toFixed(1)} s`);
    const badge = html("span", "cpf-badge", li, it.worker || "-");
    if (wi !== undefined) badge.style.background = WORKER_COLORS[wi % WORKER_COLORS.length];
    html("span", "cpf-text", li, it.text);
    if (it.reason) html("span", "cpf-reason", li, it.reason);
  }
}

function renderAlerts(st) {
  st.alerts.innerHTML = "";
  for (const it of st.alertItems.slice().reverse()) {
    const row = html("div", `cpf-alert cpf-alert-${it.kind}`, st.alerts);
    html("span", "cpf-t", row, `${it.t.toFixed(1)} s`);
    html("span", "cpf-text", row, it.text);
  }
}

function renderCounters(st, d) {
  st.counters.innerHTML = "";
  for (const c of d.counters) {
    const box = html("div", "cpf-counter", st.counters);
    html("div", "cpf-cval", box, c.value);
    html("div", "cpf-clabel", box, c.label);
  }
}

export default function (component) {
  const { data, parentElement } = component;
  if (!data) return;
  let root = parentElement.querySelector(".cpf-root");
  if (!root) root = setup(parentElement);
  const st = root.__cpf;
  if (st.data && st.data.run_key !== data.run_key) {   // new run: forget what was seen
    st.logItems = [];
    st.seenDone = new Set();
    st.seenEvent = new Set();
    st.seenDecision = -1;
    st.alertItems = [];
  }
  st.data = data;
  renderCounters(st, data);
  drawStatic(st, data);
  animate(st, data);
}
