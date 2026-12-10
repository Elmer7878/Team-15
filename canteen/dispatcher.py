"""Earliest-finish dispatch with a bounded load-balancing adjustment."""

import time

from . import config


def candidate_windows(conn, category):
    return conn.execute(
        "SELECT * FROM windows WHERE category = ? AND active = 1 ORDER BY id",
        (category,),
    ).fetchall()


def pending_counts(conn):
    rows = conn.execute(
        "SELECT window_id, COUNT(*) AS n FROM orders"
        " WHERE status IN (?,?) GROUP BY window_id",
        config.ACTIVE_STATUSES,
    ).fetchall()
    return {row["window_id"]: row["n"] for row in rows}


def option_for(win, queue, prep_seconds, slot_start, now):
    wait = queue * win["serve_seconds"]
    earliest = now + wait + prep_seconds
    ready = max(earliest, slot_start or 0)
    return {
        "window_id": win["id"],
        "code": win["code"],
        "name": win["name"],
        "queue": queue,
        "wait_seconds": wait,
        "ready_at": int(ready),
        "ready_hhmm": time.strftime("%H:%M", time.localtime(ready)),
        "load_seconds": wait,
    }


def choose(conn, category, prep_seconds, slot_start=None, now=None):
    now = int(time.time() if now is None else now)
    pending = pending_counts(conn)
    windows = candidate_windows(conn, category)
    if not windows:
        raise ValueError("No window serves category %s" % category)
    options = [
        option_for(window, pending.get(window["id"], 0), prep_seconds, slot_start, now)
        for window in windows
    ]
    options.sort(key=lambda option: (option["ready_at"], option["queue"], option["window_id"]))
    best = dict(options[0])
    if len(options) > 1:
        avg_load = sum(option["load_seconds"] for option in options) / len(options)
        limit = avg_load * (1 + config.LOAD_BALANCE_LIMIT)
        if best["load_seconds"] > limit and best["load_seconds"] > 0:
            quietest = dict(min(options, key=lambda option: (option["load_seconds"], option["ready_at"])))
            if (
                quietest["window_id"] != best["window_id"]
                and quietest["ready_at"] <= best["ready_at"] + config.BALANCE_TOLERANCE_SECONDS
            ):
                moved_from = best["code"]
                earliest = options[0]
                best = quietest
                best["decision"] = "balanced"
                best["reason"] = (
                    "%s was carrying %d%% more work than the average, so the order "
                    "was moved to %s (only %d min later)."
                    % (
                        moved_from,
                        int((earliest["load_seconds"] / avg_load - 1) * 100),
                        best["code"],
                        round((best["ready_at"] - earliest["ready_at"]) / 60),
                    )
                )
                best["options"] = options
                return best
    best["decision"] = "earliest"
    if len(options) == 1:
        best["reason"] = "%s is the only counter serving this dish." % best["code"]
    else:
        second = options[1]
        gap = second["ready_at"] - best["ready_at"]
        if gap < 30 and second["queue"] > best["queue"]:
            best["reason"] = (
                "%s and %s can both meet the %s pickup time; %s was chosen because "
                "it carries fewer orders (%d vs %d)."
                % (
                    best["code"], second["code"], best["ready_hhmm"], best["code"],
                    best["queue"], second["queue"],
                )
            )
        elif gap < 30:
            best["reason"] = "%s and %s are equally busy; %s was picked first." % (
                best["code"], second["code"], best["code"]
            )
        else:
            best["reason"] = "%s finishes %d min before %s (%s vs %s)." % (
                best["code"], max(1, round(gap / 60)), second["code"],
                best["ready_hhmm"], second["ready_hhmm"],
            )
    best["options"] = options
    return best


def what_if(conn, extra_orders=10, now=None):
    extra_orders = max(0, int(extra_orders))
    pending = pending_counts(conn)
    rows = []
    for window in conn.execute("SELECT * FROM windows WHERE active = 1 ORDER BY id"):
        queue = pending.get(window["id"], 0)
        rows.append({
            "code": window["code"],
            "queue_now": queue,
            "wait_now_min": round(queue * window["serve_seconds"] / 60, 1),
            "wait_after_min": round((queue + extra_orders) * window["serve_seconds"] / 60, 1),
        })
    return rows
