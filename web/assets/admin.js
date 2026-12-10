/* Manager dashboard: analytics and preparation advice. */
const $ = (selector) => document.querySelector(selector);
const isPeakMinute = (minute) => (minute >= 690 && minute < 780) || (minute >= 1050 && minute < 1140);
let loading = false;

async function boot() {
  $("#btnDemo").onclick = async () => {
    try {
      const data = await API.post("/api/demo/orders", { count: 6 });
      toast("Created and paid: " + data.created.join(", "), 3000); loadAll();
    } catch (err) { toast(err.message); }
  };
  $("#btnReset").onclick = async () => {
    if (!confirm("Rebuild the demo database? All manual orders will be lost.")) return;
    try { await API.post("/api/demo/reset"); toast("Database rebuilt"); setTimeout(loadAll, 400); }
    catch (err) { toast(err.message); }
  };
  window.__redraw = loadAll;
  await loadAll(); setInterval(loadAll, 15000);
}
async function loadAll() {
  if (loading) return;
  loading = true;
  try {
    const [ov, tr, ds, ad] = await Promise.all([
      API.get("/api/analytics/overview"), API.get("/api/analytics/trend"),
      API.get("/api/analytics/dishes"), API.get("/api/analytics/prep-advice"),
    ]);
    renderOverview(ov); renderTrend(tr); renderWindows(ov); renderBalance(ov); renderDishes(ds); renderAdvice(ad);
    $("#headMeta").textContent = ov.day + " · " + (ov.is_peak ? "peak hour" : "off peak") + " · updated " + new Date().toLocaleTimeString("en-GB");
  } catch (err) { $("#headMeta").textContent = "Cannot reach the server: " + err.message; }
  finally { loading = false; }
}
function renderOverview(ov) {
  $("#kOrders").textContent = ov.orders_today;
  $("#kOrdersSub").textContent = ov.picked_today + " handed over · " + ov.active_orders + " active";
  $("#kRevenue").textContent = money(ov.revenue_today);
  $("#kRevSub").textContent = "avg ticket " + money(ov.avg_ticket);
  $("#kWait").textContent = ov.avg_wait_min + " min";
  $("#kPrep").textContent = ov.prep_error_pct == null ? "–" : ov.prep_error_pct + "%";
  $("#prepCard").classList.toggle("good", ov.prep_error_pct != null && ov.prep_error_pct <= ov.prep_error_target);
  $("#prepCard").classList.toggle("warn", ov.prep_error_pct != null && ov.prep_error_pct > ov.prep_error_target);
  $("#kActive").textContent = ov.active_orders;
}
function renderTrend(tr) {
  bars($("#cTrend"), tr.buckets.map((bucket) => ({
    value: bucket.orders, label: bucket.label,
    color: isPeakMinute(bucket.minute) ? "#1e4fa8" : "#a9c1e8",
  })), { unit: "orders / 30 min" });
  lineChart($("#cWeek"), tr.daily.map((day) => ({ value: day.orders, label: day.date })));
}
function renderWindows(ov) {
  const max = Math.max(...ov.windows.map((window) => window.utilization), 1);
  $("#tWindows").innerHTML = '<tr><th>Window</th><th>Queue</th><th>Wait</th><th>Served</th><th style="width:150px">Utilization</th></tr>' + ov.windows.map((window) => `<tr><td><b>${esc(window.code)}</b> <span class="muted small">${esc(window.name)}</span></td><td class="num">${window.queue}</td><td class="num">${window.wait_high_min}m</td><td class="num">${window.served}</td><td><div class="mini"><i style="width:${Math.max(3, window.utilization / max * 100)}%"></i></div><span class="small muted">${window.utilization}%</span></td></tr>`).join("");
}
function renderBalance(ov) {
  const load = ov.load;
  const meaningful = load.total_queue >= 10;
  const pct = meaningful ? load.imbalance_pct : 0;
  donut($("#cBalance"), Math.min(100, pct), pct > 20 ? "#b42318" : pct > 0 ? "#d99a2b" : "#0f7a55", "imbalance");
  $("#balanceText").innerHTML = `Total in queue: <b>${load.total_queue}</b> students<br/>Busiest window: <b>${esc(load.busiest || "–")}</b>, quietest: <b>${esc(load.quietest || "–")}</b><br/>` + (meaningful ? `Imbalance <b style="color:${pct <= 20 ? "#0f7a55" : "#b42318"}">${load.imbalance_pct}%</b> vs target ≤ 20%` : '<span class="muted">Traffic is low — imbalance is not meaningful yet.<br/>Target stays ≤ 20%.</span>');
}
function renderDishes(ds) {
  $("#tDishes").innerHTML = '<tr><th>Dish</th><th>Portions</th><th style="width:110px">Share</th></tr>' + (ds.dishes.length ? ds.dishes.map((dish) => `<tr><td><b>${esc(dish.name)}</b></td><td class="num">${dish.qty}</td><td><div class="mini"><i style="width:${dish.share}%"></i></div><span class="small muted">${dish.share}% · ${money(dish.revenue)}</span></td></tr>`).join("") : '<tr><td colspan="3" class="muted">No sales data yet.</td></tr>');
}
function renderAdvice(ad) {
  $("#adviceTitle").textContent = `Preparation advice · slot ${ad.slot}`;
  $("#tAdvice").innerHTML = `<tr><th>Category</th><th>Window</th><th>Avg ${ad.basis_days}d</th><th>Prepare</th><th>Ordered</th></tr>` + (ad.rows.length ? ad.rows.map((row) => `<tr><td><b>${esc(row.category)}</b></td><td class="num">${esc(row.windows)}</td><td class="num">${row.avg_7d}</td><td class="num" style="color:#1e4fa8;font-weight:800">${row.suggested}</td><td class="num">${row.ordered_today}</td></tr>`).join("") : '<tr><td colspan="5" class="muted">No matching history for this slot.</td></tr>');
  $("#adviceNote").textContent = `Method: average of the same 30-minute slot over ${ad.basis_days} days, + ${ad.safety_margin_pct}% safety margin.`;
}

boot();
