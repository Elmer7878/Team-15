/* Student flow: queue -> menu -> cart -> payment -> tracking. */
const state = {
  windows: [], menu: { dishes: [], windows: [] }, cart: {}, filter: "ALL",
  slots: [], slot: null, pending: null, detailId: null, detailStatus: null,
  myIds: JSON.parse(localStorage.getItem("t15_orders") || "[]"),
};
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

async function boot() {
  bindTabs(); bindSheets();
  $("#btnRefresh").onclick = () => refreshQueue(true);
  $("#btnCheckout").onclick = openCheckout;
  $("#btnPlace").onclick = placeOrder;
  $("#btnPay").onclick = payOrder;
  $("#customer").value = localStorage.getItem("t15_name") || "";
  await loadMenu(); await refreshQueue();
  tickClock(); setInterval(tickClock, 1000);
  setInterval(() => { if ($("#view-queue").classList.contains("active")) refreshQueue(); }, 30000);
  setInterval(pollDetail, 2000);
  refreshMyOrders();
}

function tickClock() { $("#clock").textContent = new Date().toLocaleTimeString("en-GB"); }
function bindTabs() {
  $$(".tabbar button").forEach((button) => button.onclick = () => switchView(button.dataset.view));
  const initial = location.hash.replace("#", "");
  if (["queue", "menu", "orders"].includes(initial)) switchView(initial);
}
function switchView(name) {
  $$(".tabbar button").forEach((button) => button.classList.toggle("on", button.dataset.view === name));
  $$(".view").forEach((view) => view.classList.toggle("active", view.id === "view-" + name));
  $("#views").scrollTop = 0;
  if (name === "orders") refreshMyOrders();
  if (name === "queue") refreshQueue();
}
function bindSheets() {
  $$('[data-close]').forEach((button) => button.onclick = closeSheets);
  $("#mask").onclick = closeSheets;
}
function openSheet(id) { closeSheets(); $("#mask").classList.add("show"); $(id).classList.add("show"); }
function closeSheets() {
  $("#mask").classList.remove("show");
  $$(".sheet").forEach((sheet) => sheet.classList.remove("show"));
}

async function refreshQueue(showToast) {
  try {
    const data = await API.get("/api/windows");
    state.windows = data.windows; renderStatus(data); renderQueue(data);
    if (showToast) toast("Queue updated");
  } catch (err) { $("#queueSub").textContent = "Cannot reach the server: " + err.message; }
}
function renderStatus(data) {
  const pill = $("#statusPill");
  const mode = !data.open ? "closed" : data.peak ? "peak" : "open";
  const label = !data.open ? "CLOSED" : data.peak ? "PEAK HOUR" : "OPEN";
  pill.className = "pill " + mode;
  pill.innerHTML = '<i class="dot"></i> <span>' + label + "</span>";
}
function renderQueue(data) {
  const ws = data.windows;
  const totalQueue = ws.reduce((sum, w) => sum + w.queue, 0);
  const avg = ws.length ? ws.reduce((sum, w) => sum + w.queue * w.serve_seconds, 0) / ws.length / 60 : 0;
  const free = ws.filter((w) => w.queue === 0).length;
  $("#kQueue").textContent = totalQueue;
  $("#kWait").textContent = avg.toFixed(0) + "m";
  $("#kFree").textContent = free + "/" + ws.length;
  $("#queueSub").textContent = data.peak ? "Peak hour — compare the windows before you walk over." : "Live queue of every window, updated every 30 seconds.";
  $("#queueFoot").textContent = "Last update " + clock(data.now) + " · waiting time is an estimate, shown as a range";
  const maxLoad = Math.max(1, ...ws.map((w) => w.load_seconds));
  $("#queueList").innerHTML = ws.map((w) => {
    const pct = Math.round(w.load_seconds / maxLoad * 100);
    const cls = pct > 66 ? "high" : pct > 33 ? "mid" : "";
    const wait = w.queue === 0 ? "No queue" : w.wait_low_min + "–" + w.wait_high_min + " min";
    const detail = w.data_available ? "approx. " + (w.serve_seconds / 60).toFixed(1) + " min / person" : '<span class="tag red">Data unavailable</span>';
    return `<div class="wrow"><div class="code">${esc(w.code)}</div><div class="name"><b>${esc(w.name)}</b><span>${w.queue} in queue · ${w.served_today} served today</span><div class="bar"><i class="${cls}" style="width:${Math.max(4, pct)}%"></i></div></div><div class="wait"><b>${wait}</b><span>${detail}</span></div></div>`;
  }).join("");
}

async function loadMenu() {
  try { state.menu = await API.get("/api/menu"); renderMenu(); }
  catch (err) { $("#dishList").innerHTML = `<div class="empty"><strong>Menu unavailable</strong>${esc(err.message)}</div>`; }
}
function renderMenu() {
  const cats = [...new Set(state.menu.dishes.map((d) => d.category))];
  $("#chips").innerHTML = ["ALL", ...cats].map((cat) => `<button class="chip ${cat === state.filter ? "on" : ""}" data-cat="${esc(cat)}">${cat === "ALL" ? "All dishes" : esc(cat)}</button>`).join("");
  $$("#chips .chip").forEach((button) => button.onclick = () => { state.filter = button.dataset.cat; renderMenu(); });
  const list = state.menu.dishes.filter((d) => state.filter === "ALL" || d.category === state.filter);
  $("#dishList").innerHTML = list.map((d) => `<div class="dish"><div class="thumb">${emoji(d.category)}</div><div class="info"><b>${esc(d.name)}</b><div class="meta"><span>${d.windows.map(esc).join(" / ")}</span><span>ready in ~${d.prep_min} min</span>${d.sold_7d > 180 ? '<span class="tag gold">Popular</span>' : ""}</div></div><div class="price">${d.price}<small> MOP</small></div><button class="add" data-add="${d.id}" aria-label="Add ${esc(d.name)}">+</button></div>`).join("");
  $$('[data-add]').forEach((button) => button.onclick = () => addToCart(Number(button.dataset.add)));
  renderCart();
}
function emoji(cat) {
  return { RICE:"🍚", NOODLES:"🍜", BBQ:"🍖", SICHUAN:"🌶", VEG:"🥬", WESTERN:"🍔", SOUP:"🥣", DRINKS:"🥤" }[cat] || "🍽";
}
function addToCart(id) {
  const dish = state.menu.dishes.find((d) => d.id === id);
  const existing = cartItems()[0];
  if (dish && existing && dish.category !== existing.category) {
    toast("Please order from one dish category at a time", 3000); return;
  }
  if ((state.cart[id] || 0) >= 10) { toast("Maximum quantity is 10"); return; }
  state.cart[id] = (state.cart[id] || 0) + 1;
  renderCart(); toast("Added to cart");
}
function cartItems() {
  return Object.entries(state.cart).map(([id, qty]) => {
    const dish = state.menu.dishes.find((d) => d.id === Number(id));
    return dish ? { ...dish, qty, unit_cents: dish.price_cents } : null;
  }).filter(Boolean);
}
function renderCart() {
  const items = cartItems();
  const count = items.reduce((sum, item) => sum + item.qty, 0);
  const total = items.reduce((sum, item) => sum + item.qty * item.unit_cents, 0) / 100;
  $("#cartTotal").textContent = money(total);
  $("#cartCount").textContent = count + (count === 1 ? " item" : " items");
  $("#cartbar").classList.toggle("show", count > 0);
}

async function openCheckout() {
  if (!cartItems().length) return;
  renderCartLines();
  try {
    const data = await API.get("/api/slots");
    state.slots = data.slots;
    state.slot = (state.slots.find((slot) => slot.available) || {}).start || null;
    renderSlots();
    $("#btnPlace").disabled = !state.slot;
    openSheet("#sheetCheckout");
  } catch (err) { toast(err.message); }
}
function renderCartLines() {
  const items = cartItems();
  $("#cartLines").innerHTML = items.map((item) => `<div class="line-item"><span>${esc(item.name)}</span><span class="qty-pick"><button data-dec="${item.id}">−</button><b>${item.qty}</b><button data-inc="${item.id}">+</button><span class="mono" style="margin-left:8px">${money(item.qty * item.unit_cents / 100)}</span></span></div>`).join("");
  $$('[data-inc]').forEach((button) => button.onclick = () => {
    const id = button.dataset.inc;
    if (state.cart[id] < 10) state.cart[id]++;
    refreshCheckout();
  });
  $$('[data-dec]').forEach((button) => button.onclick = () => {
    const id = button.dataset.dec; state.cart[id]--;
    if (state.cart[id] <= 0) delete state.cart[id];
    refreshCheckout();
  });
  const total = items.reduce((sum, item) => sum + item.qty * item.unit_cents, 0) / 100;
  $("#checkoutTotal").textContent = money(total);
}
function refreshCheckout() {
  if (!cartItems().length) { closeSheets(); renderCart(); return; }
  renderCartLines(); renderCart();
}
function renderSlots() {
  $("#slotGrid").innerHTML = state.slots.map((slot) => `<button class="slot ${slot.start === state.slot ? "on" : ""}" data-slot="${slot.start}" ${slot.available ? "" : "disabled"}><b>${slot.label}</b><span>${slot.available ? slot.remaining + " left" : "full"}</span></button>`).join("");
  $$('[data-slot]').forEach((button) => button.onclick = () => {
    state.slot = Number(button.dataset.slot); $("#btnPlace").disabled = false; renderSlots();
  });
}
async function placeOrder() {
  const items = cartItems();
  if (!items.length || !state.slot) return;
  const name = $("#customer").value.trim();
  localStorage.setItem("t15_name", name);
  $("#btnPlace").disabled = true;
  try {
    const data = await API.post("/api/orders", {
      customer: name || "Student",
      items: items.map((item) => ({ dish_id: item.id, qty: item.qty })),
      slot_start: state.slot,
    });
    state.pending = data.order; rememberOrder(data.order.id);
    state.cart = {}; renderCart(); showPayment(data.order);
  } catch (err) { toast(err.message, 3200); $("#btnPlace").disabled = false; }
}
function showPayment(order) {
  $("#payAmount").textContent = money(order.total);
  $("#paySummary").innerHTML = `<b>${esc(order.code)}</b> · ${esc(order.window.code)} ${esc(order.window.name)}<br/>Pickup at <b>${order.pickup_label}</b>, meal ready around <b>${order.promised_label}</b>.<br/><span class="small">${esc(order.dispatch ? order.dispatch.reason : order.note || "")}</span>`;
  openSheet("#sheetPay");
}
async function payOrder() {
  if (!state.pending) return;
  $("#btnPay").disabled = true;
  try {
    const data = await API.post(`/api/orders/${state.pending.id}/pay`);
    state.pending = null; closeSheets(); refreshQueue(); refreshMyOrders(); showOrder(data.order);
    toast("Paid · the kitchen has your order");
  } catch (err) { toast(err.message, 3000); }
  finally { $("#btnPay").disabled = false; }
}

function rememberOrder(id) {
  if (!state.myIds.includes(id)) state.myIds.push(id);
  state.myIds = state.myIds.slice(-20);
  localStorage.setItem("t15_orders", JSON.stringify(state.myIds));
}
async function refreshMyOrders() {
  if (!state.myIds.length) {
    $("#orderList").innerHTML = '<div class="empty"><strong>No order yet</strong>Pick a dish from the menu to start.</div>';
    $("#orderBadge").style.display = "none"; return;
  }
  try {
    const data = await API.get("/api/my-orders?ids=" + state.myIds.join(","));
    const active = data.orders.filter((o) => ["CREATED", "PAID", "PREPARING", "READY"].includes(o.status));
    const badge = $("#orderBadge"); badge.style.display = active.length ? "flex" : "none"; badge.textContent = active.length;
    $("#orderList").innerHTML = data.orders.length ? data.orders.map((o) => {
      const tag = { CREATED:"amber", PAID:"blue", PREPARING:"blue", READY:"green", PICKED:"", CANCELLED:"red" }[o.status] || "";
      return `<div class="card" data-order="${o.id}" style="cursor:pointer"><div style="display:flex;justify-content:space-between;gap:8px"><div><div class="mono" style="font-size:17px;font-weight:800">${esc(o.code)}</div><div class="small muted" style="margin-top:4px">${esc(o.window.code)} ${esc(o.window.name)} · ${o.items.length} item(s) · ${money(o.total)}</div></div><div style="text-align:right"><span class="tag ${tag}">${esc(o.status_label)}</span><div class="small muted" style="margin-top:6px">pickup ${o.pickup_label}</div></div></div></div>`;
    }).join("") : '<div class="empty"><strong>No saved order</strong>Pick a dish from the menu to start.</div>';
    $$('[data-order]').forEach((card) => card.onclick = () => showOrderById(Number(card.dataset.order)));
  } catch (err) { $("#orderList").innerHTML = `<div class="empty"><strong>Cannot load orders</strong>${esc(err.message)}</div>`; }
}
async function showOrderById(id) {
  try { const data = await API.get("/api/orders/" + id); showOrder(data.order); }
  catch (err) { toast(err.message); }
}
function showOrder(order) {
  state.detailId = order.id; state.detailStatus = order.status;
  renderDetail(order); openSheet("#sheetOrder");
}
function renderDetail(o) {
  state.detailStatus = o.status;
  const sequence = ["PAID", "PREPARING", "READY", "PICKED"];
  const idx = sequence.indexOf(o.status);
  const steps = [["Paid",0],["Cooking",1],["Ready",2],["Picked up",3]].map(([label, i]) => {
    const cls = o.status === "CREATED" || o.status === "CANCELLED" ? "" : i < idx ? "done" : i === idx ? "now" : "";
    return `<div class="st ${cls}"><div class="b">✓</div><span>${label}</span></div>`;
  }).join("");
  let countdown;
  if (o.status === "READY") countdown = `<div class="countdown"><b>Your meal is ready</b> — show ${esc(o.code)} at ${esc(o.window.code)}</div>`;
  else if (o.status === "CREATED") countdown = '<div class="countdown">Waiting for payment · this order is not with the kitchen yet</div>';
  else if (o.status === "PICKED") countdown = `<div class="countdown">Enjoy your meal · picked up at ${o.events.length ? o.events[o.events.length - 1].time : ""}</div>`;
  else if (o.status === "CANCELLED") countdown = '<div class="countdown">This order has been cancelled.</div>';
  else countdown = `<div class="countdown">Ready in <b id="cd">${mmss(o.seconds_left)}</b> · at ${esc(o.window.code)} ${esc(o.window.name)}</div>`;
  $("#orderDetail").innerHTML = `<div class="code-big"><div class="code">${esc(o.code)}</div><div class="at">Pickup window <b>${esc(o.window.code)} · ${esc(o.window.name)}</b><br/>promised for <b>${o.promised_label}</b> · slot ${o.pickup_label}</div></div><div class="steps">${steps}</div>${countdown}<div class="reason">${esc(o.note || "")}</div><div class="section-title"><h2>Your items</h2><span>${money(o.total)}</span></div>${o.items.map((item) => `<div class="line-item"><span>${esc(item.name)} × ${item.qty}</span><span class="mono">${money(item.line)}</span></div>`).join("")}<div class="section-title"><h2>Timeline</h2></div>${o.events.map((event) => `<div class="line-item"><span>${esc(event.label)}</span><span class="muted small">${event.time} · ${esc(event.detail || "")}</span></div>`).join("")}${o.status === "CREATED" ? `<button class="btn block ok" id="btnPayNow" style="margin-top:14px">Pay ${money(o.total)}</button>` : ""}${["CREATED","PAID","PREPARING"].includes(o.status) ? '<button class="btn block ghost" id="btnCancel" style="margin-top:14px">Cancel order</button>' : ""}`;
  const payBtn = $("#btnPayNow");
  if (payBtn) payBtn.onclick = async () => {
    try { const data = await API.post(`/api/orders/${o.id}/pay`); renderDetail(data.order); refreshMyOrders(); refreshQueue(); }
    catch (err) { toast(err.message); }
  };
  const cancelBtn = $("#btnCancel");
  if (cancelBtn) cancelBtn.onclick = async () => {
    try { const data = await API.post(`/api/orders/${o.id}/cancel`); renderDetail(data.order); refreshMyOrders(); refreshQueue(); toast("Order cancelled"); }
    catch (err) { toast(err.message); }
  };
}
async function pollDetail() {
  if (!$("#sheetOrder").classList.contains("show") || !state.detailId) return;
  try {
    const data = await API.get("/api/orders/" + state.detailId);
    const order = data.order;
    const cd = document.getElementById("cd");
    if (cd && order.status === state.detailStatus) cd.textContent = mmss(order.seconds_left);
    if (order.status !== state.detailStatus) { renderDetail(order); refreshMyOrders(); refreshQueue(); }
  } catch (err) { /* Keep the current view during a temporary network error. */ }
}

boot();
