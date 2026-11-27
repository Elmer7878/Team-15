# Canteen Smart Ordering & Meal-Pickup Scheduling System

Team 15 · Software Engineering course project for universities

Something gone wrong on oct.22 when we tried to submit to Github that we didn't submit it successfully. A week later we still have the same problem and can't find a solving method.

A working implementation of the system described in Task 1 (Project Proposal) and
Task 2 (User Requirements Specification):

| Module (owner) | What it does | Requirement |
|---|---|---|
| Student app (Li Hao) | Queue page, menu, cart, pickup slot, WeChat-Pay sandbox, order tracking | REQ-1.1 – 1.5, 1.7 |
| Dispatch engine (Liang Zhanwei) | Chooses the window with the earliest finish time, keeps load difference ≤ 20 % | REQ-1.6, Task-1 metric |
| Analytics dashboard (Shang Bohan) | KPI cards, 30-min trend, utilization, top dishes, preparation advice | Task-1 analytics module |

## Run it

```bash
python run.py            # first run creates and seeds data/canteen.db automatically
# or
python run.py --reset    # rebuild the demo database
python run.py --port 8766
```

No third-party package is needed - Python 3.8+ standard library only.

| URL | Page |
|---|---|
| http://127.0.0.1:8765/ | Student app (phone frame) |
| http://127.0.0.1:8765/staff | Window terminal for canteen staff |
| http://127.0.0.1:8765/admin | Manager dashboard |
| http://127.0.0.1:8765/api/meta | JSON API root |

Open three browser windows side by side for the demo: order on the student app,
watch the order appear on the window terminal, and see the KPIs move on the dashboard.

## Project layout

```
run.py                  entry point (bootstraps DB, starts server + background worker)
canteen/
  config.py             every requirement-driven constant, traced to requirement ids
  db.py                 SQLite schema + connection helper
  seed.py               10 windows, 50 dishes, ~4,000 orders of 7-day history
  queue_service.py      waiting-time estimate = queue x average serving time (REQ-1.1)
  dispatcher.py         earliest-finish rule + 20 % load-balance rule (REQ-1.6)
  order_service.py      order lifecycle CREATED→PAID→PREPARING→READY→PICKED
  analytics.py          KPIs, trends, utilization, preparation advice
  api.py                URL routes (JSON API)
  http_server.py        threaded stdlib HTTP server + static files
web/
  index.html + student.js   student app
  staff.html + staff.js     window terminal
  admin.html + admin.js     manager dashboard
  assets/style.css, common.js
data/canteen.db         created at runtime
```

## Demo script (90 seconds)

1. Student app → Queue: windows sorted by waiting time, shown as a range.
2. Menu → add 2 dishes → Checkout → pick a pickup slot → Place order → Pay.
3. The order shows its pickup code, the chosen window and the dispatch reason.
4. Window terminal: the order arrives, click *Mark ready*, then *Picked up*.
5. Dashboard: orders/30-min chart, utilization, preparation advice for the next slot.

## Notes for the review

- WeChat login / WeChat Pay are **sandboxed** locally (the URS requires the official
  interface in production; the stub is clearly marked in `order_service.pay`).
- The window terminals "report" every 30 s from a background worker
  (`http_server.start_background_worker`); a window silent > 2 min is shown as
  *Data unavailable* (URS 6.9).
- Waiting time is always a range, never an exact promise (URS 6.4).
- Data: JSON over HTTP locally; production traffic would use HTTPS (SEC-1.1).
