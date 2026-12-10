"""Order lifecycle: CREATED -> PAID -> PREPARING -> READY -> PICKED."""

import re
import time

from . import config, dispatcher, queue_service


class OrderError(Exception):
    """A business-rule violation that the API exposes as HTTP 400."""


def next_code(conn, now=None):
    """Return a globally unique code; the database constraint spans all dates."""
    rows = conn.execute("SELECT code FROM orders").fetchall()
    largest = 0
    for row in rows:
        match = re.fullmatch(r"A(\d+)", row["code"])
        if match:
            largest = max(largest, int(match.group(1)))
    return "A%03d" % (largest + 1)


def menu(conn):
    windows = [dict(row) for row in conn.execute(
        "SELECT * FROM windows WHERE active = 1 ORDER BY id"
    )]
    dishes = [dict(row) for row in conn.execute(
        "SELECT * FROM dishes ORDER BY category, id"
    )]
    by_cat = {}
    for window in windows:
        by_cat.setdefault(window["category"], []).append(window["code"])
    for dish in dishes:
        dish["price"] = "%.2f" % (dish["price_cents"] / 100)
        dish["windows"] = by_cat.get(dish["category"], [])
        dish["prep_min"] = round(dish["prep_seconds"] / 60, 1)
    return {"windows": windows, "dishes": dishes, "currency": config.CURRENCY}


def _load_items(conn, items):
    if not isinstance(items, list) or not items:
        raise OrderError("The cart is empty.")
    rows, total, categories, prep = [], 0, set(), 0
    for item in items:
        if not isinstance(item, dict) or "dish_id" not in item:
            raise OrderError("Each cart item needs a dish_id.")
        try:
            qty = int(item.get("qty", 1))
            dish_id = int(item["dish_id"])
        except (TypeError, ValueError):
            raise OrderError("Dish id and quantity must be integers.")
        if qty < 1 or qty > 10:
            raise OrderError("Quantity must be between 1 and 10.")
        dish = conn.execute("SELECT * FROM dishes WHERE id = ?", (dish_id,)).fetchone()
        if dish is None:
            raise OrderError("Unknown dish %s." % dish_id)
        rows.append((dish, qty))
        total += dish["price_cents"] * qty
        categories.add(dish["category"])
        prep = max(prep, dish["prep_seconds"])
    if len(categories) > 1:
        raise OrderError("One order must stay inside one dish category.")
    prep += 20 * (sum(qty for _, qty in rows) - 1)
    return rows, total, categories.pop(), prep


def create(conn, customer, items, slot_start=None, now=None):
    now = int(time.time() if now is None else now)
    customer = (customer or "").strip()[:40] or "Guest"
    rows, total, category, prep = _load_items(conn, items)
    try:
        conn.execute("BEGIN IMMEDIATE")
        available_slots = queue_service.slots(conn, now)
        slots = {slot["start"]: slot for slot in available_slots}
        if slot_start is None:
            slot_start = next(
                (slot["start"] for slot in available_slots if slot["available"]), None
            )
        if slot_start is None:
            raise OrderError("Every pickup slot in the next 30 minutes is full.")
        try:
            slot_start = int(slot_start)
        except (TypeError, ValueError):
            raise OrderError("Pickup slot must be an integer timestamp.")
        slot = slots.get(slot_start)
        if slot is None:
            raise OrderError("That pickup slot is not offered any more.")
        if not slot["available"]:
            raise OrderError("That pickup slot is full, please choose another one.")
        chosen = dispatcher.choose(conn, category, prep, slot_start, now)
        code = next_code(conn, now)
        cur = conn.execute(
            "INSERT INTO orders (code, customer, window_id, status, pickup_slot,"
            " promised_ready, prep_seconds, total_cents, channel, created_at, note)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                code, customer, chosen["window_id"], "CREATED", slot_start,
                chosen["ready_at"], prep, total, "MINIAPP", now, chosen["reason"],
            ),
        )
        order_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO order_items (order_id, dish_id, name, qty, unit_cents)"
            " VALUES (?,?,?,?,?)",
            [(order_id, dish["id"], dish["name"], qty, dish["price_cents"]) for dish, qty in rows],
        )
        _event(conn, order_id, "CREATED", now, "Order placed")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    result = get(conn, order_id, now)
    result["dispatch"] = {
        "decision": chosen["decision"],
        "reason": chosen["reason"],
        "options": chosen["options"],
    }
    return result


def pay(conn, order_id, now=None):
    now = int(time.time() if now is None else now)
    order = _require(conn, order_id)
    if order["status"] != "CREATED":
        raise OrderError("Only an unpaid order can be paid.")
    conn.execute("UPDATE orders SET status = 'PAID', paid_at = ? WHERE id = ?", (now, order_id))
    _event(conn, order_id, "PAID", now, "Paid with WeChat Pay (sandbox)")
    conn.commit()
    return get(conn, order_id, now)


def mark_ready(conn, order_id, now=None):
    now = int(time.time() if now is None else now)
    order = _require(conn, order_id)
    if order["status"] not in ("PAID", "PREPARING"):
        raise OrderError("This order is not waiting in the kitchen.")
    conn.execute("UPDATE orders SET status = 'READY', ready_at = ? WHERE id = ?", (now, order_id))
    _event(conn, order_id, "READY", now, "Marked ready by the window terminal")
    conn.commit()
    return get(conn, order_id, now)


def pickup(conn, order_id, now=None):
    now = int(time.time() if now is None else now)
    order = _require(conn, order_id)
    if order["status"] != "READY":
        raise OrderError("The meal is not ready yet.")
    conn.execute("UPDATE orders SET status = 'PICKED', picked_at = ? WHERE id = ?", (now, order_id))
    window = conn.execute(
        "SELECT serve_seconds FROM windows WHERE id = ?", (order["window_id"],)
    ).fetchone()
    conn.execute(
        "INSERT INTO serve_log (window_id, served_at, seconds) VALUES (?,?,?)",
        (order["window_id"], now, window["serve_seconds"] if window else 60),
    )
    _event(conn, order_id, "PICKED", now, "Meal handed over")
    conn.commit()
    return get(conn, order_id, now)


def cancel(conn, order_id, now=None):
    now = int(time.time() if now is None else now)
    order = _require(conn, order_id)
    if order["status"] in ("READY", "PICKED", "CANCELLED"):
        raise OrderError("This order cannot be cancelled.")
    conn.execute("UPDATE orders SET status = 'CANCELLED' WHERE id = ?", (order_id,))
    _event(conn, order_id, "CANCELLED", now, "Cancelled by the student")
    conn.commit()
    return get(conn, order_id, now)


def advance(conn, now=None):
    """Advance due orders and expire unpaid orders after ten minutes."""
    now = int(time.time() if now is None else now)
    moved = 0
    for row in conn.execute(
        "SELECT id, status, created_at, paid_at, promised_ready FROM orders"
        " WHERE status IN ('CREATED','PAID','PREPARING')"
    ).fetchall():
        if row["status"] == "CREATED":
            if now - row["created_at"] >= config.UNPAID_TIMEOUT_SECONDS:
                conn.execute("UPDATE orders SET status = 'CANCELLED' WHERE id = ?", (row["id"],))
                _event(conn, row["id"], "CANCELLED", now, "Automatic: payment timeout")
                moved += 1
            continue
        if now >= row["promised_ready"]:
            conn.execute(
                "UPDATE orders SET status = 'READY', ready_at = ? WHERE id = ?",
                (row["promised_ready"], row["id"]),
            )
            _event(conn, row["id"], "READY", row["promised_ready"], "Automatic: promised time")
            moved += 1
        elif row["status"] == "PAID" and row["paid_at"] and now - row["paid_at"] >= 45:
            conn.execute("UPDATE orders SET status = 'PREPARING' WHERE id = ?", (row["id"],))
            _event(conn, row["id"], "PREPARING", now, "Kitchen started")
            moved += 1
    if moved:
        conn.commit()
    return moved


def _event(conn, order_id, status, at, detail):
    conn.execute(
        "INSERT INTO events (order_id, status, at, detail) VALUES (?,?,?,?)",
        (order_id, status, int(at), detail),
    )


def _require(conn, order_id):
    row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        raise OrderError("Order %s does not exist." % order_id)
    return row


def get(conn, order_id, now=None):
    now = int(time.time() if now is None else now)
    row = _require(conn, order_id)
    window = conn.execute("SELECT * FROM windows WHERE id = ?", (row["window_id"],)).fetchone()
    items = conn.execute(
        "SELECT name, qty, unit_cents FROM order_items WHERE order_id = ?", (order_id,)
    ).fetchall()
    events = conn.execute(
        "SELECT status, at, detail FROM events WHERE order_id = ? ORDER BY at, id", (order_id,)
    ).fetchall()
    return {
        "id": row["id"],
        "code": row["code"],
        "customer": row["customer"],
        "status": row["status"],
        "status_label": config.STATUS_LABEL.get(row["status"], row["status"]),
        "window": {"id": window["id"], "code": window["code"], "name": window["name"]},
        "pickup_slot": row["pickup_slot"],
        "pickup_label": time.strftime("%H:%M", time.localtime(row["pickup_slot"])),
        "promised_ready": row["promised_ready"],
        "promised_label": time.strftime("%H:%M", time.localtime(row["promised_ready"])),
        "prep_seconds": row["prep_seconds"],
        "total_cents": row["total_cents"],
        "total": "%.2f" % (row["total_cents"] / 100),
        "currency": config.CURRENCY,
        "created_at": row["created_at"],
        "seconds_left": max(0, row["promised_ready"] - now)
        if row["status"] in ("PAID", "PREPARING") else 0,
        "note": row["note"],
        "items": [
            {
                "name": item["name"], "qty": item["qty"], "unit_cents": item["unit_cents"],
                "line": "%.2f" % (item["unit_cents"] * item["qty"] / 100),
            }
            for item in items
        ],
        "events": [
            {
                "status": event["status"],
                "label": config.STATUS_LABEL.get(event["status"], event["status"]),
                "at": event["at"],
                "time": time.strftime("%H:%M", time.localtime(event["at"])),
                "detail": event["detail"],
            }
            for event in events
        ],
    }


def window_queue(conn, window_id, now=None):
    now = int(time.time() if now is None else now)
    rows = conn.execute(
        "SELECT * FROM orders WHERE window_id = ?"
        " AND status IN ('PAID','PREPARING','READY')"
        " ORDER BY status = 'READY', promised_ready, id",
        (window_id,),
    ).fetchall()
    out = []
    for row in rows:
        items = conn.execute(
            "SELECT COALESCE(SUM(qty), 0) FROM order_items WHERE order_id = ?", (row["id"],)
        ).fetchone()[0]
        out.append({
            "id": row["id"], "code": row["code"], "status": row["status"],
            "status_label": config.STATUS_LABEL.get(row["status"], row["status"]),
            "customer": row["customer"], "items": items,
            "promised": time.strftime("%H:%M", time.localtime(row["promised_ready"])),
            "seconds_left": max(0, row["promised_ready"] - now),
            "late": now > row["promised_ready"] and row["status"] != "READY",
        })
    return out
