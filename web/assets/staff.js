/* Window terminal: receive orders, mark ready, and hand over. */
let currentWindow = Number(new URLSearchParams(location.search).get("w") || 0);
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

async function boot() { await refresh(); setInterval(refresh, 2000); }
async function refresh() {
  try {
    const url = "/api/staff/queue" + (currentWindow ? "?window_id=" + currentWindow : "");
    const data = await API.get(url);
    currentWindow = data.window.id; render(data);
  } catch (err) {
    $("#headMeta").textContent = "Connection problem: " + err.message;
    $("#connTag").className = "tag red"; $("#connTag").textContent = "OFFLINE";
  }
}
function render(data) {
  $("#connTag").className = "tag green"; $("#connTag").textContent = "LIVE";
  $("#headMeta").textContent = `${data.window.code} · ${data.window.name} · serving one student every ~${(data.window.serve_seconds / 60).toFixed(1)} min`;
  $("#winList").innerHTML = data.windows.map((w) => {
    const q = w.id === data.window.id && data.view ? data.view.queue : "";
    return `<button class="${w.id === currentWindow ? "on" : ""}" data-w="${w.id}"><span class="c">${esc(w.code)}</span><span class="n">${esc(w.name)}</span>${q !== "" ? `<span class="q">${q} ▸</span>` : ""}</button>`;
  }).join("");
  $$('[data-w]').forEach((button) => button.onclick = () => {
    currentWindow = Number(button.dataset.w);
    history.replaceState(null, "", "/staff?w=" + currentWindow); refresh();
  });
  const view = data.view || {};
  $("#kQueue").textContent = view.queue ?? "–";
  $("#kWait").textContent = view.queue ? view.wait_low_min + "–" + view.wait_high_min + "m" : "0m";
  $("#kServed").textContent = view.served_today ?? "–";
  const orders = data.orders || [];
  const ready = orders.filter((order) => order.status === "READY");
  const cooking = orders.filter((order) => order.status !== "READY");
  $("#kReady").textContent = ready.length;
  $("#tickNote").textContent = "auto refresh 2s · " + clock(data.now);
  $("#incoming").innerHTML = cooking.length ? cooking.map((order) => `<div class="order-card ${order.late ? "late" : ""}"><div class="top"><div><span class="code">${esc(order.code)}</span><div class="meta"><span><b>${order.items}</b> item(s)</span><span>for <b>${esc(order.customer)}</b></span><span>promised ${order.promised}</span></div></div><div class="right"><span class="tag ${order.late ? "red" : "blue"}">${esc(order.status_label)}</span><div class="mono" style="margin-top:6px;font-weight:800;color:${order.late ? "#b42318" : "#101828"}">${mmss(order.seconds_left)}</div><button class="btn sm ok" data-ready="${order.id}" style="margin-top:8px">Mark ready</button></div></div></div>`).join("") : '<div class="empty"><strong>All caught up</strong>No order is waiting for this window.</div>';
  $("#readyList").innerHTML = ready.length ? ready.map((order) => `<div class="order-card ready"><div class="top"><div><span class="code">${esc(order.code)}</span><div class="meta"><span>${order.items} item(s) · ${esc(order.customer)}</span></div></div><button class="btn sm" data-pickup="${order.id}">Picked up</button></div></div>`).join("") : '<div class="empty"><strong>Nothing ready</strong>Meals appear here when done.</div>';
  $$('[data-ready]').forEach((button) => button.onclick = async () => {
    try { await API.post(`/api/orders/${button.dataset.ready}/ready`); toast("Marked ready"); refresh(); }
    catch (err) { toast(err.message); }
  });
  $$('[data-pickup]').forEach((button) => button.onclick = async () => {
    try { await API.post(`/api/orders/${button.dataset.pickup}/pickup`); toast("Handed over"); refresh(); }
    catch (err) { toast(err.message); }
  });
}

boot();
