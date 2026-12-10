/* Shared API, formatting, escaping, and canvas chart helpers. */
const API = {
  async get(path) {
    const res = await fetch(path, { headers: { Accept: "application/json" } });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
    return data;
  },
  async post(path, body) {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
    return data;
  },
};

function toast(msg, ms = 2200) {
  let el = document.querySelector(".toast");
  if (!el) {
    el = document.createElement("div");
    el.className = "toast";
    document.body.appendChild(el);
  }
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove("show"), ms);
}

const money = (v) => "MOP " + Number(v).toFixed(2);
const mmss = (sec) => {
  sec = Math.max(0, Math.round(sec));
  return Math.floor(sec / 60) + ":" + String(sec % 60).padStart(2, "0");
};
const clock = (ts) => new Date(ts * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function prepCanvas(canvas) {
  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  const w = Math.max(120, rect.width || canvas.parentElement.clientWidth);
  const h = Number(canvas.dataset.h || 180);
  canvas.width = w * dpr;
  canvas.height = h * dpr;
  canvas.style.height = h + "px";
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  return { ctx, w, h };
}

function axis(ctx, w, h, pad, max, steps = 4) {
  ctx.strokeStyle = "#eef1f5";
  ctx.fillStyle = "#98a2b3";
  ctx.font = "10px 'Segoe UI', sans-serif";
  ctx.lineWidth = 1;
  for (let i = 0; i <= steps; i++) {
    const y = pad.t + (h - pad.t - pad.b) * (i / steps);
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
    ctx.fillText(String(Math.round(max * (1 - i / steps))), 2, y + 3);
  }
}

function bars(canvas, points, opts = {}) {
  const { ctx, w, h } = prepCanvas(canvas);
  const pad = { l: 26, r: 6, t: 10, b: 22 };
  const max = Math.max(1, ...points.map((p) => p.value));
  axis(ctx, w, h, pad, max);
  const n = Math.max(1, points.length);
  const plotW = w - pad.l - pad.r;
  const bw = plotW / n;
  points.forEach((p, i) => {
    const bh = (h - pad.t - pad.b) * (p.value / max);
    const x = pad.l + i * bw + bw * 0.18;
    const y = h - pad.b - bh;
    ctx.fillStyle = p.color || (p.highlight ? "#1e4fa8" : "#a9c1e8");
    if (bh > 0) {
      const r = Math.min(3, bh / 2);
      ctx.beginPath(); ctx.moveTo(x, h - pad.b); ctx.lineTo(x, y + r);
      ctx.quadraticCurveTo(x, y, x + r, y); ctx.lineTo(x + bw * .64 - r, y);
      ctx.quadraticCurveTo(x + bw * .64, y, x + bw * .64, y + r);
      ctx.lineTo(x + bw * .64, h - pad.b); ctx.closePath(); ctx.fill();
    }
    if (i % Math.ceil(n / 9) === 0) {
      ctx.fillStyle = "#98a2b3"; ctx.font = "9.5px 'Segoe UI', sans-serif";
      ctx.fillText(p.label, x - 2, h - pad.b + 13);
    }
  });
  if (opts.unit) {
    ctx.fillStyle = "#98a2b3"; ctx.font = "9.5px 'Segoe UI', sans-serif";
    ctx.fillText(opts.unit, pad.l, 8);
  }
}

function lineChart(canvas, points) {
  const { ctx, w, h } = prepCanvas(canvas);
  const pad = { l: 30, r: 8, t: 12, b: 22 };
  const max = Math.max(1, ...points.map((p) => p.value));
  axis(ctx, w, h, pad, max, 3);
  if (!points.length) return;
  const plotW = w - pad.l - pad.r;
  const step = points.length > 1 ? plotW / (points.length - 1) : plotW;
  const x = (i) => pad.l + i * step;
  const y = (v) => h - pad.b - (h - pad.t - pad.b) * (v / max);
  const grad = ctx.createLinearGradient(0, pad.t, 0, h - pad.b);
  grad.addColorStop(0, "rgba(30,79,168,.22)"); grad.addColorStop(1, "rgba(30,79,168,0)");
  ctx.beginPath(); ctx.moveTo(x(0), h - pad.b);
  points.forEach((p, i) => ctx.lineTo(x(i), y(p.value)));
  ctx.lineTo(x(points.length - 1), h - pad.b); ctx.closePath(); ctx.fillStyle = grad; ctx.fill();
  ctx.beginPath();
  points.forEach((p, i) => i ? ctx.lineTo(x(i), y(p.value)) : ctx.moveTo(x(i), y(p.value)));
  ctx.strokeStyle = "#1e4fa8"; ctx.lineWidth = 2; ctx.lineJoin = "round"; ctx.stroke();
  points.forEach((p, i) => {
    ctx.beginPath(); ctx.arc(x(i), y(p.value), 2.6, 0, Math.PI * 2);
    ctx.fillStyle = "#fff"; ctx.fill(); ctx.strokeStyle = "#1e4fa8"; ctx.lineWidth = 1.6; ctx.stroke();
    ctx.fillStyle = "#98a2b3"; ctx.font = "9.5px 'Segoe UI', sans-serif";
    ctx.fillText(p.label, x(i) - 9, h - pad.b + 13);
  });
}

function donut(canvas, percent, color, label) {
  const { ctx, w, h } = prepCanvas(canvas);
  const cx = w / 2, cy = h / 2, r = Math.min(w, h) / 2 - 8;
  ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.strokeStyle = "#eef1f5"; ctx.lineWidth = 12; ctx.stroke();
  const p = Math.max(0, Math.min(100, percent)) / 100;
  ctx.beginPath(); ctx.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + p * Math.PI * 2);
  ctx.strokeStyle = color; ctx.lineWidth = 12; ctx.lineCap = "round"; ctx.stroke();
  ctx.fillStyle = "#101828"; ctx.font = "700 20px 'Segoe UI', sans-serif"; ctx.textAlign = "center";
  ctx.fillText(Math.round(percent) + "%", cx, cy + 4);
  ctx.fillStyle = "#98a2b3"; ctx.font = "10px 'Segoe UI', sans-serif"; ctx.fillText(label, cx, cy + 20); ctx.textAlign = "left";
}

window.addEventListener("resize", () => { if (window.__redraw) window.__redraw(); });
