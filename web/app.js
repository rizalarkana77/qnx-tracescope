// QNX TraceScope UI: canvas timeline per CPU + stats + event table.
let DATA = null;
let enabledClasses = new Set();
const PALETTE = ["#f97583","#79b8ff","#85e89d","#ffab70","#d2a8ff","#56d4dd","#f8e71c","#ff7eb6"];
const threadColor = {};
function colorFor(key) {
  if (!(key in threadColor)) threadColor[key] = PALETTE[Object.keys(threadColor).length % PALETTE.length];
  return threadColor[key];
}

async function load() {
  const r = await fetch("/api/trace");
  DATA = await r.json();
  enabledClasses = new Set(Object.keys(DATA.stats.by_class));
  buildFilters(); renderAll();
}

function buildFilters() {
  const el = document.getElementById("filters");
  el.innerHTML = "";
  for (const cls of Object.keys(DATA.stats.by_class)) {
    const lab = document.createElement("label");
    const cb = document.createElement("input");
    cb.type = "checkbox"; cb.checked = true;
    cb.onchange = () => { cb.checked ? enabledClasses.add(cls) : enabledClasses.delete(cls); renderAll(); };
    lab.append(cb, " " + cls + " ");
    el.append(lab);
  }
}

function renderAll() { renderMeta(); renderCards(); renderTimeline(); renderThreads(); renderInversions(); renderEvents(); }

function renderMeta() {
  const h = DATA.trace.header;
  document.getElementById("meta").textContent =
    `${h.format} · sys=${h.sysname} · machine=${h.machine} · CPUs=${h.cpu_num} · cycles/sec=${h.cycles_per_sec}`;
}

function card(k, v) { return `<div class="card"><div class="v">${v}</div><div class="k">${k}</div></div>`; }
function renderCards() {
  const s = DATA.stats;
  document.getElementById("cards").innerHTML = [
    card("events", s.event_count),
    card("duration (µs)", s.duration_us),
    card("context switches", s.context_switches),
    card("IPC round-trips", s.ipc.count),
    card("IPC round-trip avg (µs)", s.ipc.roundtrip_us_avg),
    card("IPC round-trip max (µs)", s.ipc.roundtrip_us_max),
    card("interrupts", s.interrupts.count),
    card("IRQ handler avg (µs)", s.interrupts.duration_us_avg),
    card("prio-inversion suspects", s.priority_inversions.length),
  ].join("");
}

function viewWindow() {
  const zoom = +document.getElementById("zoom").value;
  const scroll = +document.getElementById("scroll").value / 100;
  const total = DATA.trace.duration_us || 1;
  const span = total / zoom;
  const start = scroll * (total - span);
  return [start, start + span];
}

function renderTimeline() {
  const cv = document.getElementById("timeline");
  const ctx = cv.getContext("2d");
  const W = cv.width, H = cv.height;
  ctx.clearRect(0, 0, W, H);
  const cpus = DATA.trace.header.cpu_num;
  const laneH = Math.min(90, (H - 30) / cpus);
  const [t0, t1] = viewWindow();
  const x = t => 60 + (t - t0) / (t1 - t0) * (W - 70);
  ctx.fillStyle = "#8b98a5"; ctx.font = "11px sans-serif";
  for (let c = 0; c < cpus; c++) {
    const y = 20 + c * laneH;
    ctx.fillText("CPU" + c, 8, y + laneH / 2);
    ctx.strokeStyle = "#26303a"; ctx.strokeRect(60, y, W - 70, laneH - 8);
  }
  // thread running bars
  const open = {};
  cv._bars = [];
  for (const e of DATA.trace.events) {
    if (!enabledClasses.has(e.class)) continue;
    const key = e.pid + ":" + e.tid;
    if (e.class === "THREAD" && e.event === "THRUNNING") open[key] = e;
    else if (e.class === "THREAD" && ["THSTOPPED","THDEAD","THNANOSLEEP","THSEND","THMUTEX"].includes(e.event) && open[key]) {
      const s = open[key]; delete open[key];
      if (e.ts_us < t0 || s.ts_us > t1) continue;
      const y = 20 + s.cpu * laneH + 4;
      ctx.fillStyle = colorFor(key);
      const bx = x(Math.max(s.ts_us, t0)), bw = Math.max(1, x(Math.min(e.ts_us, t1)) - bx);
      ctx.fillRect(bx, y, bw, laneH - 16);
      cv._bars.push({x: bx, y, w: bw, h: laneH - 16,
        label: `${key} prio=${s.param} ${s.ts_us.toFixed(1)}–${e.ts_us.toFixed(1)} µs (CPU${s.cpu})`});
    } else if (e.event === "INT_ENTR" && e.ts_us >= t0 && e.ts_us <= t1) {
      const y = 20 + e.cpu * laneH;
      ctx.fillStyle = "#f8e71c";
      ctx.beginPath(); ctx.moveTo(x(e.ts_us), y + 2); ctx.lineTo(x(e.ts_us) - 3, y + 9); ctx.lineTo(x(e.ts_us) + 3, y + 9); ctx.fill();
    } else if (e.class === "THREAD" && ["THSEND","THRECEIVE","THREPLY"].includes(e.event) && e.ts_us >= t0 && e.ts_us <= t1) {
      const y = 20 + e.cpu * laneH + laneH - 12;
      ctx.fillStyle = "#56d4dd";
      ctx.beginPath(); ctx.arc(x(e.ts_us), y, 2.5, 0, 7); ctx.fill();
    } else if (e.class === "THREAD" && e.event === "THMUTEX" && e.ts_us >= t0 && e.ts_us <= t1) {
      const y = 20 + e.cpu * laneH + laneH - 12;
      ctx.fillStyle = "#ff7eb6"; ctx.fillRect(x(e.ts_us) - 1, y - 4, 2, 8);
    }
  }
  ctx.fillStyle = "#8b98a5";
  ctx.fillText(t0.toFixed(0) + " µs", 60, H - 4);
  ctx.fillText(t1.toFixed(0) + " µs", W - 80, H - 4);
}

function renderThreads() {
  const s = DATA.stats;
  const total = Object.values(s.threads).reduce((a, t) => a + t.run_us, 0) || 1;
  const rows = Object.entries(s.threads).sort((a, b) => b[1].run_us - a[1].run_us)
    .map(([k, t]) => `<tr><td><span style="color:${colorFor(k)}">■</span> ${k}</td><td>${t.prio}</td><td>${t.runs}</td><td>${t.run_us}</td><td>${(100 * t.run_us / total).toFixed(1)}%</td></tr>`);
  document.querySelector("#threads tbody").innerHTML = rows.join("");
}

function renderInversions() {
  const inv = DATA.stats.priority_inversions;
  document.getElementById("inversions").innerHTML = inv.length
    ? inv.map(i => `<li>CPU${i.cpu} @ ${i.at_us} µs — thread ${i.blocked} (prio ${i.blocked_prio}) blocked on mutex while ${i.running} (prio ${i.running_prio}) runs</li>`).join("")
    : "<li>none detected</li>";
}

function renderEvents() {
  const rows = DATA.trace.events.filter(e => enabledClasses.has(e.class)).slice(0, 200)
    .map(e => `<tr><td>${e.ts_us}</td><td>${e.cpu}</td><td>${e.class}</td><td>${e.event}</td><td>${e.pid}</td><td>${e.tid}</td><td>${e.param}</td></tr>`);
  document.querySelector("#events tbody").innerHTML = rows.join("");
}

document.getElementById("zoom").oninput = renderTimeline;
document.getElementById("scroll").oninput = renderTimeline;
document.getElementById("file").onchange = async ev => {
  const f = ev.target.files[0]; if (!f) return;
  const r = await fetch("/api/upload", {method: "POST", body: await f.arrayBuffer()});
  const j = await r.json();
  if (j.ok) load(); else alert("Parse error: " + j.error);
};
const cv = document.getElementById("timeline");
const tip = document.getElementById("tooltip");
cv.onmousemove = ev => {
  const r = cv.getBoundingClientRect();
  const mx = (ev.clientX - r.left) * cv.width / r.width, my = (ev.clientY - r.top) * cv.height / r.height;
  const bar = (cv._bars || []).find(b => mx >= b.x && mx <= b.x + b.w && my >= b.y && my <= b.y + b.h);
  if (bar) { tip.style.display = "block"; tip.textContent = bar.label;
    tip.style.left = (ev.clientX + 12) + "px"; tip.style.top = (ev.clientY + 12) + "px"; }
  else tip.style.display = "none";
};
load();
