"""Queue monitoring, waiting-time estimates, and pickup slots."""

import time

from . import config


def is_open(now=None):
    now = time.time() if now is None else now
    if config.DEMO_ALWAYS_OPEN:
        return True
    return config.OPEN_HOUR <= time.localtime(now).tm_hour < config.CLOSE_HOUR


def in_peak(now=None):
    now = time.time() if now is None else now
    lt = time.localtime(now)
    minute = lt.tm_hour * 60 + lt.tm_min
    return any(start <= minute < end for start, end in config.PEAK_PERIODS)


def learned_serve_seconds(conn, window_id, fallback):
    row = conn.execute(
        "SELECT AVG(seconds) AS avg_s, COUNT(*) AS n FROM ("
        " SELECT seconds FROM serve_log WHERE window_id = ?"
        " ORDER BY served_at DESC LIMIT 50)",
        (window_id,),
    ).fetchone()
    if row and row["n"] and row["avg_s"]:
        return max(1, int(row["avg_s"]))
    return fallback or config.AVG_SERVE_FALLBACK


def pending_counts(conn):
    rows = conn.execute(
        "SELECT window_id, COUNT(*) AS n FROM orders"
        " WHERE status IN (?,?) GROUP BY window_id",
        config.ACTIVE_STATUSES,
    ).fetchall()
    return {row["window_id"]: row["n"] for row in rows}


def load_seconds(count, serve_seconds):
    return count * serve_seconds


def wait_range(wait_sec):
    low = max(0, int(round(wait_sec * config.PROMISE_RANGE_LOW / 60)))
    high = max(low + 1, int(round(wait_sec * config.PROMISE_RANGE_HIGH / 60)))
    return low, high


def window_views(conn, now=None):
    now = int(time.time() if now is None else now)
    pending = pending_counts(conn)
    served_today = {
        row["window_id"]: row["n"]
        for row in conn.execute(
            "SELECT window_id, COUNT(*) AS n FROM orders WHERE status = 'PICKED'"
            " AND picked_at >= ? GROUP BY window_id",
            (now - 86400,),
        ).fetchall()
    }
    views = []
    for window in conn.execute("SELECT * FROM windows WHERE active = 1 ORDER BY id"):
        count = pending.get(window["id"], 0)
        serve = learned_serve_seconds(conn, window["id"], window["serve_seconds"])
        wait = load_seconds(count, serve)
        low, high = wait_range(wait)
        age = None if window["last_report"] is None else now - window["last_report"]
        views.append({
            "id": window["id"],
            "code": window["code"],
            "name": window["name"],
            "category": window["category"],
            "queue": count,
            "serve_seconds": serve,
            "wait_low_min": low,
            "wait_high_min": high,
            "load_seconds": wait,
            "data_available": age is not None and age <= config.STALE_SECONDS,
            "age_seconds": age,
            "served_today": served_today.get(window["id"], 0),
        })
    views.sort(key=lambda view: (view["wait_high_min"], view["queue"], view["id"]))
    return views


def load_report(views):
    loads = [view["load_seconds"] for view in views]
    if not loads:
        return {
            "avg_load_min": 0,
            "imbalance_pct": 0,
            "busiest": None,
            "quietest": None,
            "total_queue": 0,
        }
    avg = sum(loads) / len(loads)
    busiest = max(views, key=lambda view: view["load_seconds"])
    quietest = min(views, key=lambda view: view["load_seconds"])
    imbalance = 0 if avg == 0 else round((max(loads) - min(loads)) / avg * 100, 1)
    return {
        "avg_load_min": round(avg / 60, 1),
        "imbalance_pct": imbalance,
        "busiest": busiest["code"],
        "quietest": quietest["code"],
        "total_queue": sum(view["queue"] for view in views),
    }


def slot_capacity(conn):
    total = conn.execute(
        "SELECT SUM(serve_seconds) AS s FROM windows WHERE active = 1"
    ).fetchone()["s"] or 1
    per_slot = (60 * 60 / total) * (config.SLOT_MINUTES / 60) * 60
    return max(4, int(per_slot * config.SLOT_CAPACITY_RATIO))


def slots(conn, now=None):
    now = int(time.time() if now is None else now)
    step = config.SLOT_MINUTES * 60
    base = now - now % step
    capacity = slot_capacity(conn)
    used = {}
    for row in conn.execute(
        "SELECT pickup_slot, COUNT(*) AS n FROM orders"
        " WHERE status NOT IN ('CANCELLED') AND pickup_slot >= ?"
        " GROUP BY pickup_slot",
        (base,),
    ).fetchall():
        used[row["pickup_slot"]] = row["n"]
    result = []
    for k in range(1, config.MAX_LEAD_MINUTES // config.SLOT_MINUTES + 1):
        start = base + k * step
        lead = (start - now) // 60
        if lead < config.MIN_LEAD_MINUTES - config.SLOT_MINUTES:
            continue
        taken = used.get(start, 0)
        result.append({
            "start": start,
            "label": time.strftime("%H:%M", time.localtime(start)),
            "lead_min": max(0, int(lead)),
            "capacity": capacity,
            "remaining": max(0, capacity - taken),
            "available": taken < capacity,
        })
    return result
