"""HTTP API: URL routing and JSON-facing validation."""

import random
import re
import time

from . import analytics, config, dispatcher, order_service, queue_service, seed
from .db import connect, init_db

ROUTES = []


def route(method, pattern):
    def wrapper(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), fn))
        return fn
    return wrapper


@route("GET", r"/api/meta")
def meta(conn, match, query, body):
    now = int(time.time())
    return 200, {
        "now": now,
        "clock": time.strftime("%H:%M:%S", time.localtime(now)),
        "open": queue_service.is_open(now),
        "peak": queue_service.in_peak(now),
        "demo_always_open": config.DEMO_ALWAYS_OPEN,
        "opening_hours": "%02d:00 - %02d:00" % (config.OPEN_HOUR, config.CLOSE_HOUR),
        "slot_minutes": config.SLOT_MINUTES,
        "lead_minutes": [config.MIN_LEAD_MINUTES, config.MAX_LEAD_MINUTES],
        "currency": config.CURRENCY,
        "project": "Canteen Smart Ordering & Meal-Pickup Scheduling System",
        "team": "Team 15",
    }


@route("GET", r"/api/windows")
def windows(conn, match, query, body):
    now = int(time.time())
    views = queue_service.window_views(conn, now)
    return 200, {
        "now": now,
        "open": queue_service.is_open(now),
        "peak": queue_service.in_peak(now),
        "windows": views,
        "load": queue_service.load_report(views),
    }


@route("GET", r"/api/menu")
def menu(conn, match, query, body):
    return 200, order_service.menu(conn)


@route("GET", r"/api/slots")
def slots(conn, match, query, body):
    now = int(time.time())
    return 200, {"now": now, "slots": queue_service.slots(conn, now)}


@route("POST", r"/api/orders")
def create_order(conn, match, query, body):
    order = order_service.create(
        conn, body.get("customer"), body.get("items") or [], body.get("slot_start")
    )
    return 201, {"order": order}


@route("GET", r"/api/orders/(\d+)")
def get_order(conn, match, query, body):
    return 200, {"order": order_service.get(conn, int(match.group(1)))}


@route("GET", r"/api/my-orders")
def my_orders(conn, match, query, body):
    ids = [int(value) for value in (query.get("ids", "") or "").split(",") if value.strip().isdigit()]
    orders = []
    for order_id in ids[-20:]:
        try:
            orders.append(order_service.get(conn, order_id))
        except order_service.OrderError:
            continue
    orders.sort(key=lambda order: order["created_at"], reverse=True)
    return 200, {"orders": orders}


@route("POST", r"/api/orders/(\d+)/pay")
def pay(conn, match, query, body):
    return 200, {"order": order_service.pay(conn, int(match.group(1)))}


@route("POST", r"/api/orders/(\d+)/cancel")
def cancel(conn, match, query, body):
    return 200, {"order": order_service.cancel(conn, int(match.group(1)))}


@route("GET", r"/api/staff/queue")
def staff_queue(conn, match, query, body):
    now = int(time.time())
    try:
        window_id = int(query.get("window_id", 0) or 0)
    except ValueError:
        raise order_service.OrderError("window_id must be an integer.")
    if not window_id:
        row = conn.execute("SELECT id FROM windows ORDER BY id LIMIT 1").fetchone()
        if row is None:
            raise order_service.OrderError("No windows are configured.")
        window_id = row["id"]
    window = conn.execute("SELECT * FROM windows WHERE id = ?", (window_id,)).fetchone()
    if window is None:
        raise order_service.OrderError("Unknown window %s." % window_id)
    views = {view["id"]: view for view in queue_service.window_views(conn, now)}
    return 200, {
        "now": now,
        "window": dict(window),
        "view": views.get(window_id),
        "orders": order_service.window_queue(conn, window_id, now),
        "windows": [dict(row) for row in conn.execute(
            "SELECT id, code, name FROM windows ORDER BY id"
        )],
    }


@route("POST", r"/api/orders/(\d+)/ready")
def ready(conn, match, query, body):
    return 200, {"order": order_service.mark_ready(conn, int(match.group(1)))}


@route("POST", r"/api/orders/(\d+)/pickup")
def pickup(conn, match, query, body):
    return 200, {"order": order_service.pickup(conn, int(match.group(1)))}


@route("GET", r"/api/analytics/overview")
def overview(conn, match, query, body):
    return 200, analytics.overview(conn)


@route("GET", r"/api/analytics/trend")
def trend(conn, match, query, body):
    days = int(query.get("days", 1) or 1)
    return 200, {
        "buckets": analytics.trend(conn, days=max(1, min(days, 7))),
        "daily": analytics.daily(conn),
    }


@route("GET", r"/api/analytics/dishes")
def dishes(conn, match, query, body):
    return 200, {"dishes": analytics.top_dishes(conn)}


@route("GET", r"/api/analytics/prep-advice")
def prep_advice(conn, match, query, body):
    return 200, analytics.prep_advice(conn)


@route("GET", r"/api/analytics/what-if")
def what_if(conn, match, query, body):
    extra = max(0, min(int(query.get("extra", 10) or 10), 1000))
    return 200, {"extra": extra, "rows": dispatcher.what_if(conn, extra)}


@route("POST", r"/api/demo/orders")
def demo_orders(conn, match, query, body):
    count = int((body or {}).get("count", 5))
    rng = random.Random()
    dishes = conn.execute("SELECT * FROM dishes").fetchall()
    by_cat = {}
    for dish in dishes:
        by_cat.setdefault(dish["category"], []).append(dish)
    if not by_cat:
        raise order_service.OrderError("The menu is empty.")
    made = []
    for _ in range(max(1, min(count, 20))):
        category = rng.choice(list(by_cat))
        picks = rng.sample(by_cat[category], rng.randint(1, min(2, len(by_cat[category]))))
        order = order_service.create(
            conn, "demo-student", [{"dish_id": dish["id"], "qty": 1} for dish in picks]
        )
        order = order_service.pay(conn, order["id"])
        made.append(order["code"])
    return 201, {"created": made}


@route("POST", r"/api/demo/reset")
def demo_reset(conn, match, query, body):
    conn.close()
    init_db(reset=True)
    fresh = connect()
    try:
        total = seed.seed_all(fresh)
        seed.seed_live_queue(fresh)
    finally:
        fresh.close()
    return 200, {"reset": True, "seeded_orders": total}


@route("GET", r"/api/health")
def health(conn, match, query, body):
    return 200, {"ok": True, "time": int(time.time())}


def handle(method, path, query, body):
    for route_method, pattern, fn in ROUTES:
        if route_method != method:
            continue
        match = pattern.match(path)
        if not match:
            continue
        conn = connect()
        try:
            return fn(conn, match, query, body or {})
        except order_service.OrderError as exc:
            conn.rollback()
            return 400, {"error": str(exc)}
        except (TypeError, ValueError) as exc:
            conn.rollback()
            return 400, {"error": str(exc)}
        finally:
            conn.close()
    return 404, {"error": "No API route for %s %s" % (method, path)}
