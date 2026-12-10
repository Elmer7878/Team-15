"""Business analytics and meal-preparation advice."""

import math
import time

from . import config, queue_service
from .db import start_of_day

BUCKET_MINUTES = 30
PREP_SAFETY = 1.15


def _bucket(ts):
    lt = time.localtime(ts)
    minute = lt.tm_hour * 60 + lt.tm_min
    return minute - minute % BUCKET_MINUTES


def _bucket_label(minute):
    return "%02d:%02d" % (minute // 60, minute % 60)


def overview(conn, now=None):
    now = int(time.time() if now is None else now)
    day = start_of_day(now)
    row = conn.execute(
        "SELECT COUNT(*) AS orders, COALESCE(SUM(total_cents),0) AS revenue,"
        " COALESCE(AVG(total_cents),0) AS avg_ticket FROM orders"
        " WHERE created_at >= ? AND status != 'CANCELLED'",
        (day,),
    ).fetchone()
    picked = conn.execute(
        "SELECT COUNT(*) FROM orders WHERE status = 'PICKED' AND picked_at >= ?", (day,)
    ).fetchone()[0]
    active = conn.execute(
        "SELECT COUNT(*) FROM orders WHERE status IN ('PAID','PREPARING','READY')"
    ).fetchone()[0]
    wait_row = conn.execute(
        "SELECT AVG(promised_ready - created_at) AS s FROM orders"
        " WHERE created_at >= ? AND status != 'CANCELLED'",
        (day,),
    ).fetchone()
    avg_wait = (wait_row["s"] or 0) / 60
    acc = conn.execute(
        "SELECT AVG(ABS(ready_at - promised_ready)) AS err, COUNT(*) AS n FROM orders"
        " WHERE ready_at IS NOT NULL AND promised_ready IS NOT NULL AND created_at >= ?",
        (day,),
    ).fetchone()
    prep_error_pct = None
    if acc["n"]:
        prep_error_pct = round((acc["err"] / 60) / max(1.0, _avg_prep(conn, day)) * 100, 1)
    views = queue_service.window_views(conn, now)
    return {
        "day": time.strftime("%Y-%m-%d", time.localtime(now)),
        "orders_today": row["orders"],
        "revenue_today": round(row["revenue"] / 100, 2),
        "avg_ticket": round(row["avg_ticket"] / 100, 2),
        "picked_today": picked,
        "active_orders": active,
        "avg_wait_min": round(avg_wait, 1),
        "prep_error_pct": prep_error_pct,
        "prep_error_target": 15.0,
        "is_peak": queue_service.in_peak(now),
        "currency": config.CURRENCY,
        "load": queue_service.load_report(views),
        "windows": _window_table(conn, views, now, day),
    }


def _avg_prep(conn, day):
    row = conn.execute("SELECT AVG(prep_seconds) FROM orders WHERE created_at >= ?", (day,)).fetchone()
    return (row[0] or 120) / 60.0


def _window_table(conn, views, now, day):
    open_start = day + config.OPEN_HOUR * 3600
    elapsed = max(600, min(now, day + config.CLOSE_HOUR * 3600) - open_start)
    rows = []
    for view in views:
        served = conn.execute(
            "SELECT COUNT(*) FROM orders WHERE window_id = ? AND status = 'PICKED'"
            " AND picked_at >= ?",
            (view["id"], day),
        ).fetchone()[0]
        busy = served * view["serve_seconds"]
        utilization = min(100.0, busy / elapsed * 100)
        rows.append({
            "code": view["code"], "name": view["name"], "queue": view["queue"],
            "wait_high_min": view["wait_high_min"], "served": served,
            "utilization": round(utilization, 1),
        })
    rows.sort(key=lambda row: -row["utilization"])
    return rows


def trend(conn, now=None, days=1):
    now = int(time.time() if now is None else now)
    days = max(1, int(days))
    day = start_of_day(now)
    buckets = {
        minute: {"minute": minute, "label": _bucket_label(minute), "orders": 0, "revenue": 0}
        for minute in range(config.OPEN_HOUR * 60, config.CLOSE_HOUR * 60, BUCKET_MINUTES)
    }
    rows = conn.execute(
        "SELECT created_at, total_cents FROM orders WHERE created_at >= ?"
        " AND created_at < ? AND status != 'CANCELLED'",
        (day - (days - 1) * 86400, day + 86400),
    ).fetchall()
    for row in rows:
        minute = _bucket(row["created_at"])
        if minute in buckets:
            buckets[minute]["orders"] += 1
            buckets[minute]["revenue"] += row["total_cents"] / 100
    for bucket in buckets.values():
        bucket["orders"] = bucket["orders"] if days == 1 else round(bucket["orders"] / days, 1)
        bucket["revenue"] = round(bucket["revenue"] / days, 2)
    return list(buckets.values())


def daily(conn, now=None, days=7):
    now = int(time.time() if now is None else now)
    today = start_of_day(now)
    out = []
    for i in range(days - 1, -1, -1):
        day = today - i * 86400
        row = conn.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(total_cents),0) AS rev FROM orders"
            " WHERE created_at >= ? AND created_at < ? AND status != 'CANCELLED'",
            (day, day + 86400),
        ).fetchone()
        out.append({
            "date": time.strftime("%m-%d", time.localtime(day)),
            "weekday": time.strftime("%a", time.localtime(day)),
            "orders": row["n"],
            "revenue": round(row["rev"] / 100, 2),
        })
    return out


def top_dishes(conn, limit=8):
    rows = conn.execute(
        "SELECT name, SUM(qty) AS qty, SUM(qty * unit_cents) AS revenue"
        " FROM order_items oi JOIN orders o ON o.id = oi.order_id"
        " WHERE o.created_at >= ? AND o.status != 'CANCELLED'"
        " GROUP BY name ORDER BY qty DESC LIMIT ?",
        (start_of_day() - 7 * 86400, limit),
    ).fetchall()
    top = rows[0]["qty"] if rows else 1
    return [
        {
            "name": row["name"], "qty": row["qty"],
            "revenue": round(row["revenue"] / 100, 2),
            "share": round(row["qty"] / top * 100),
        }
        for row in rows
    ]


def prep_advice(conn, now=None):
    now = int(time.time() if now is None else now)
    target = _bucket(now) + BUCKET_MINUTES
    day = start_of_day(now)
    hist_days = 7
    avg = {}
    slot_rows = conn.execute(
        "SELECT d.category AS category, o.created_at AS ts, oi.qty AS qty"
        " FROM order_items oi JOIN orders o ON o.id = oi.order_id"
        " JOIN dishes d ON d.id = oi.dish_id"
        " WHERE o.created_at >= ? AND o.created_at < ? AND o.status != 'CANCELLED'",
        (day - hist_days * 86400, day),
    ).fetchall()
    for row in slot_rows:
        if _bucket(row["ts"]) == target:
            avg[row["category"]] = avg.get(row["category"], 0) + row["qty"]
    avg = {category: value / hist_days for category, value in avg.items()}
    actual = {}
    today_rows = conn.execute(
        "SELECT d.category AS category, o.created_at AS ts, oi.qty AS qty"
        " FROM order_items oi JOIN orders o ON o.id = oi.order_id"
        " JOIN dishes d ON d.id = oi.dish_id"
        " WHERE o.created_at >= ? AND o.status != 'CANCELLED'",
        (day,),
    ).fetchall()
    for row in today_rows:
        if _bucket(row["ts"]) == target:
            actual[row["category"]] = actual.get(row["category"], 0) + row["qty"]
    windows_by_cat = {}
    for window in conn.execute("SELECT code, category FROM windows WHERE active = 1"):
        windows_by_cat.setdefault(window["category"], []).append(window["code"])
    categories = set(avg) | set(actual)
    rows = []
    for category in sorted(categories, key=lambda cat: -avg.get(cat, 0)):
        mean = avg.get(category, 0)
        suggested = math.ceil(mean * PREP_SAFETY)
        done_today = actual.get(category, 0)
        error = round(abs(suggested - done_today) / done_today * 100, 1) if done_today else None
        rows.append({
            "category": category,
            "windows": "/".join(windows_by_cat.get(category, [])),
            "avg_7d": round(mean, 1),
            "suggested": suggested,
            "ordered_today": done_today,
            "error_pct": error,
        })
    return {
        "slot": "%s - %s" % (
            _bucket_label(target), _bucket_label((target + BUCKET_MINUTES) % (24 * 60))
        ),
        "basis_days": hist_days,
        "safety_margin_pct": int((PREP_SAFETY - 1) * 100),
        "rows": rows,
    }
