"""Global configuration traced to the project requirements."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
WEB_DIR = BASE_DIR / "web"
DB_PATH = DATA_DIR / "canteen.db"

HOST = "127.0.0.1"
PORT = 8765

OPEN_HOUR = 7
CLOSE_HOUR = 20
PEAK_PERIODS = [(11 * 60 + 30, 13 * 60), (17 * 60 + 30, 19 * 60)]
SLOT_MINUTES = 10
MIN_LEAD_MINUTES = 5
MAX_LEAD_MINUTES = 30
SLOT_CAPACITY_RATIO = 0.6
LOAD_BALANCE_LIMIT = 0.20
BALANCE_TOLERANCE_SECONDS = 240
STALE_SECONDS = 120
TERMINAL_HEARTBEAT = 30
TICK_SECONDS = 5
AVG_SERVE_FALLBACK = 90
PROMISE_RANGE_LOW = 0.80
PROMISE_RANGE_HIGH = 1.25
DEMO_ALWAYS_OPEN = True
UNPAID_TIMEOUT_SECONDS = 600

ORDER_STATUSES = ["CREATED", "PAID", "PREPARING", "READY", "PICKED", "CANCELLED"]
ACTIVE_STATUSES = ("PAID", "PREPARING")
FINISHED_STATUSES = ("READY", "PICKED")
STATUS_LABEL = {
    "CREATED": "Waiting for payment",
    "PAID": "Order received",
    "PREPARING": "Being prepared",
    "READY": "Ready for pickup",
    "PICKED": "Picked up",
    "CANCELLED": "Cancelled",
}
CURRENCY = "MOP"
