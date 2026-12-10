"""Deterministic demo data: 10 windows, 50 dish rows, and seven days of history."""

import random
import time

from . import config
from .db import start_of_day

RNG = random.Random(20261115)

WINDOWS = [
    ("W1", "Cantonese BBQ", "BBQ", 100, 2),
    ("W2", "Sichuan & Hunan", "SICHUAN", 85, 2),
    ("W3", "Noodles & Dumplings", "NOODLES", 75, 2),
    ("W4", "Vegetarian", "VEG", 70, 1),
    ("W5", "Rice Bowls A", "RICE", 65, 2),
    ("W6", "Western Fast Food", "WESTERN", 90, 2),
    ("W7", "Soups & Congee", "SOUP", 60, 1),
    ("W8", "Drinks & Desserts", "DRINKS", 45, 1),
    ("W9", "Rice Bowls B", "RICE", 72, 2),
    ("W10", "Noodle Bar B", "NOODLES", 80, 2),
]

DISHES = {
    "BBQ": [
        ("Roast Duck Rice", 4200, 150),
        ("Char Siu Rice", 3600, 120),
        ("Roast Pork Rice", 3800, 120),
        ("Soya Sauce Chicken Rice", 3400, 150),
        ("BBQ Combo Platter", 5200, 210),
    ],
    "SICHUAN": [
        ("Kung Pao Chicken Rice", 3800, 180),
        ("Mapo Tofu Rice", 3200, 150),
        ("Twice Cooked Pork Rice", 3900, 180),
        ("Spicy Boiled Fish", 4800, 240),
        ("Dry Pot Cauliflower", 3300, 200),
    ],
    "NOODLES": [
        ("Beef Brisket Noodles", 3900, 150),
        ("Wonton Noodles", 3200, 120),
        ("Pork Dumplings (8 pcs)", 3000, 180),
        ("Dan Dan Noodles", 2800, 110),
        ("Fried Rice Noodles", 3100, 150),
    ],
    "VEG": [
        ("Buddha's Delight Rice", 3000, 150),
        ("Braised Tofu Rice", 2800, 140),
        ("Garlic Seasonal Greens", 2400, 100),
        ("Mushroom Claypot Rice", 3400, 200),
        ("Vegetable Curry Rice", 3100, 160),
    ],
    "RICE": [
        ("Chicken Leg Rice Bowl", 3400, 120),
        ("Pork Chop Rice Bowl", 3600, 150),
        ("Beef Onion Rice Bowl", 3800, 140),
        ("Curry Fish Ball Rice", 3000, 110),
        ("Teriyaki Chicken Rice", 3700, 135),
    ],
    "WESTERN": [
        ("Grilled Chicken Set", 4500, 240),
        ("Beef Burger & Fries", 4200, 210),
        ("Fish & Chips", 4300, 220),
        ("Pasta Bolognese", 3900, 190),
        ("Club Sandwich", 3200, 150),
    ],
    "SOUP": [
        ("Cantonese Soup of the Day", 1800, 40),
        ("Century Egg Congee", 2200, 90),
        ("Pork Bone Congee", 2400, 90),
        ("Tomato Beef Soup", 2600, 110),
        ("Sweet Corn Soup", 1600, 40),
    ],
    "DRINKS": [
        ("Iced Milk Tea", 1600, 40),
        ("Lemon Tea", 1400, 35),
        ("Soy Milk", 900, 25),
        ("Mango Sago", 2000, 70),
        ("Bottled Water", 500, 10),
    ],
}

WINDOW_WEIGHT = {
    "W1": 14, "W2": 13, "W3": 9, "W4": 6, "W5": 11,
    "W6": 11, "W7": 8, "W8": 10, "W9": 8, "W10": 10,
}
ARRIVAL_PROFILE = [
    (7 * 60 + 30, 9 * 60, 0.10),
    (11 * 60 + 30, 13 * 60, 0.52),
    (13 * 60, 15 * 60, 0.08),
    (17 * 60 + 30, 19 * 60, 0.25),
    (19 * 60, 20 * 60, 0.05),
]


def _order_code(day_offset, seq):
    return "A%03d" % seq if day_offset == 0 else "D%dA%03d" % (day_offset, seq)


def _pick_arrival_minute():
    roll = RNG.random()
    acc = 0.0
    for start, end, share in ARRIVAL_PROFILE:
        acc += share
        if roll <= acc:
            return RNG.randint(start, end)
    return RNG.randint(11 * 60 + 30, 13 * 60)


def _elapsed_share(minute_now):
    total = 0.0
    for start, end, share in ARRIVAL_PROFILE:
        if minute_now <= start:
            continue
        if minute_now >= end:
            total += share
        else:
            total += share * (minute_now - start) / (end - start)
    return total


def seed_all(conn):
    """Insert demo windows, dishes, and history into an empty database."""
    RNG.seed(20261115)
    now = int(time.time())
    conn.executemany(
        "INSERT INTO windows (code, name, category, serve_seconds, staff, last_report)"
        " VALUES (?,?,?,?,?,?)",
        [(code, name, cat, secs, staff, now) for code, name, cat, secs, staff in WINDOWS],
    )
    windows = {row["code"]: row for row in conn.execute("SELECT * FROM windows")}
    dish_rows = []
    for code, row in windows.items():
        for name, price, prep in DISHES[row["category"]]:
            dish_rows.append((name, row["category"], price, prep))
    conn.executemany(
        "INSERT INTO dishes (name, category, price_cents, prep_seconds) VALUES (?,?,?,?)",
        dish_rows,
    )
    conn.commit()
    dishes_by_cat = {}
    for dish in conn.execute("SELECT * FROM dishes"):
        dishes_by_cat.setdefault(dish["category"], []).append(dish)
    total_seeded = 0
    for day_offset in range(7, 0, -1):
        day_start = start_of_day(now - day_offset * 86400)
        n_orders = RNG.randint(520, 620)
        total_seeded += _seed_day(
            conn, dishes_by_cat, windows, day_start, day_offset, n_orders
        )
    total_seeded += _seed_today(conn, dishes_by_cat, windows, now)
    conn.execute(
        "UPDATE dishes SET sold_7d = COALESCE(("
        " SELECT SUM(oi.qty) FROM order_items oi JOIN orders o ON o.id = oi.order_id"
        " WHERE oi.dish_id = dishes.id AND o.created_at >= ?), 0)",
        (start_of_day(now) - 6 * 86400,),
    )
    conn.commit()
    return total_seeded


def _seed_day(conn, dishes_by_cat, windows, day_start, day_offset, n_orders, max_minute=None):
    minutes, attempts = [], 0
    while len(minutes) < n_orders and attempts < n_orders * 40:
        attempts += 1
        minute = _pick_arrival_minute()
        if max_minute is None or minute <= max_minute:
            minutes.append(minute)
    minutes.sort()
    rows_orders, rows_items, rows_events, rows_serve = [], [], [], []
    for idx, minute in enumerate(minutes):
        seq = idx + 1
        created = day_start + minute * 60 + RNG.randint(0, 59)
        win_code = RNG.choices(
            list(windows), weights=[WINDOW_WEIGHT[code] for code in windows]
        )[0]
        win = windows[win_code]
        dishes = RNG.sample(dishes_by_cat[win["category"]], RNG.randint(1, 2))
        prep = max(dish["prep_seconds"] for dish in dishes) + 20 * (len(dishes) - 1)
        wait = int(win["serve_seconds"] * RNG.uniform(0.6, 3.2))
        promised = created + prep + wait
        ready = promised + RNG.randint(-25, 45)
        picked = ready + RNG.randint(60, 480)
        total = sum(dish["price_cents"] for dish in dishes)
        rows_orders.append((
            _order_code(day_offset, seq), "student%02d" % RNG.randint(1, 40),
            win["id"], "PICKED", promised - prep, promised, prep, total, "MINIAPP",
            created, created + RNG.randint(5, 40), ready, picked, None,
        ))
        rows_events.append((idx, "PICKED", picked, None))
        rows_serve.append((win["id"], picked, max(1, win["serve_seconds"] + RNG.randint(-15, 35))))
        order_index = len(rows_orders) - 1
        for dish in dishes:
            rows_items.append((order_index, dish["id"], dish["name"], 1, dish["price_cents"]))
    if not rows_orders:
        return 0
    conn.executemany(
        "INSERT INTO orders (code, customer, window_id, status, pickup_slot, promised_ready,"
        " prep_seconds, total_cents, channel, created_at, paid_at, ready_at, picked_at, note)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        rows_orders,
    )
    first_id = conn.execute("SELECT MAX(id) FROM orders").fetchone()[0] - len(rows_orders) + 1
    conn.executemany(
        "INSERT INTO order_items (order_id, dish_id, name, qty, unit_cents) VALUES (?,?,?,?,?)",
        [(first_id + row[0], *row[1:]) for row in rows_items],
    )
    conn.executemany(
        "INSERT INTO events (order_id, status, at, detail) VALUES (?,?,?,?)",
        [(first_id + row[0], *row[1:]) for row in rows_events],
    )
    conn.executemany(
        "INSERT INTO serve_log (window_id, served_at, seconds) VALUES (?,?,?)",
        rows_serve,
    )
    conn.commit()
    return len(rows_orders)


def _seed_today(conn, dishes_by_cat, windows, now):
    day_start = start_of_day(now)
    minute_now = int((now - day_start) // 60)
    if minute_now < 9 * 60 or minute_now >= config.CLOSE_HOUR * 60:
        return 0
    n_orders = max(20, int(560 * _elapsed_share(minute_now)))
    return _seed_day(
        conn, dishes_by_cat, windows, day_start, 0, n_orders,
        max_minute=minute_now - 2,
    )


def seed_live_queue(conn):
    """Insert ten paid orders across six window/load entries."""
    now = int(time.time())
    live = [("W1", 1), ("W1", 2), ("W2", 1), ("W3", 2), ("W5", 3), ("W6", 1)]
    seq = conn.execute(
        "SELECT COUNT(*) FROM orders WHERE created_at >= ?", (start_of_day(now),)
    ).fetchone()[0]
    created_count = 0
    for code, load in live:
        win = conn.execute("SELECT * FROM windows WHERE code = ?", (code,)).fetchone()
        dishes = conn.execute(
            "SELECT * FROM dishes WHERE category = ? LIMIT 2", (win["category"],)
        ).fetchall()
        for _ in range(load):
            seq += 1
            dish = RNG.choice(dishes)
            prep = dish["prep_seconds"]
            created = now - RNG.randint(60, 300)
            promised = now + RNG.randint(120, 480)
            cur = conn.execute(
                "INSERT INTO orders (code, customer, window_id, status, pickup_slot,"
                " promised_ready, prep_seconds, total_cents, channel, created_at, paid_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "A%03d" % seq, "student%02d" % RNG.randint(1, 40), win["id"],
                    "PAID", promised, promised, prep, dish["price_cents"],
                    "MINIAPP", created, created + 15,
                ),
            )
            conn.execute(
                "INSERT INTO order_items (order_id, dish_id, name, qty, unit_cents)"
                " VALUES (?,?,?,?,?)",
                (cur.lastrowid, dish["id"], dish["name"], 1, dish["price_cents"]),
            )
            conn.execute(
                "INSERT INTO events (order_id, status, at, detail) VALUES (?,?,?,?)",
                (cur.lastrowid, "PAID", created + 15, "Paid by WeChat Pay (sandbox)"),
            )
            created_count += 1
    conn.commit()
    return created_count
