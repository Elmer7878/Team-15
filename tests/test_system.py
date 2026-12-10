"""Standard-library integration tests using a temporary DB and real HTTP server."""

import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from canteen import analytics, config, order_service, queue_service, seed
from canteen.db import connect, init_db
from canteen.http_server import Handler


class CanteenSystemTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="team15-canteen-test-")
        cls.old_data_dir = config.DATA_DIR
        cls.old_db_path = config.DB_PATH
        config.DATA_DIR = Path(cls.temp.name) / "data"
        config.DB_PATH = config.DATA_DIR / "canteen.db"
        init_db(reset=True)
        conn = connect()
        try:
            cls.seeded_orders = seed.seed_all(conn)
            seed.seed_live_queue(conn)
        finally:
            conn.close()
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.httpd.daemon_threads = True
        cls.server_thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.server_thread.start()
        cls.base_url = "http://127.0.0.1:%d" % cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.server_thread.join(timeout=5)
        config.DATA_DIR = cls.old_data_dir
        config.DB_PATH = cls.old_db_path
        cls.temp.cleanup()

    @classmethod
    def request(cls, method, path, body=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = Request(
            cls.base_url + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        try:
            with urlopen(request, timeout=10) as response:
                raw = response.read()
                content_type = response.headers.get("Content-Type", "")
                status = response.status
        except HTTPError as exc:
            raw = exc.read()
            content_type = exc.headers.get("Content-Type", "")
            status = exc.code
        if "application/json" in content_type:
            return status, json.loads(raw.decode("utf-8"))
        return status, raw.decode("utf-8")

    def test_01_seed_queue_and_analytics(self):
        conn = connect()
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM windows").fetchone()[0], 10)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0], 50)
            self.assertGreater(self.seeded_orders, 3000)
            views = queue_service.window_views(conn)
            self.assertEqual(len(views), 10)
            self.assertEqual(queue_service.load_report(views)["total_queue"], 10)
            self.assertTrue(queue_service.slots(conn))
            overview = analytics.overview(conn)
            self.assertEqual(len(overview["windows"]), 10)
            self.assertIn("load", overview)
            self.assertEqual(len(analytics.daily(conn)), 7)
        finally:
            conn.close()

    def test_02_business_validation(self):
        conn = connect()
        try:
            dishes = conn.execute("SELECT * FROM dishes ORDER BY id").fetchall()
            first = dishes[0]
            other = next(dish for dish in dishes if dish["category"] != first["category"])
            with self.assertRaises(order_service.OrderError):
                order_service.create(conn, "test", [
                    {"dish_id": first["id"], "qty": 1},
                    {"dish_id": other["id"], "qty": 1},
                ])
            with self.assertRaises(order_service.OrderError):
                order_service.create(conn, "test", [{"dish_id": first["id"], "qty": 11}])
        finally:
            conn.close()

    def test_03_http_pages_and_order_lifecycle(self):
        for path, marker in (("/", "Canteen Smart Ordering"), ("/staff", "Kitchen display"), ("/admin", "Manager Dashboard")):
            status, page = self.request("GET", path)
            self.assertEqual(status, 200)
            self.assertIn(marker, page)
        status, health = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(health["ok"])
        status, menu = self.request("GET", "/api/menu")
        self.assertEqual(status, 200)
        dish = menu["dishes"][0]
        status, slots = self.request("GET", "/api/slots")
        self.assertEqual(status, 200)
        slot = next(item for item in slots["slots"] if item["available"])
        payload = {
            "customer": "HTTP Test",
            "items": [{"dish_id": dish["id"], "qty": 2}],
            "slot_start": slot["start"],
        }
        status, created = self.request("POST", "/api/orders", payload)
        self.assertEqual(status, 201)
        order = created["order"]
        self.assertEqual(order["status"], "CREATED")
        self.assertEqual(order["total_cents"], dish["price_cents"] * 2)
        order_id = order["id"]
        status, paid = self.request("POST", "/api/orders/%d/pay" % order_id)
        self.assertEqual(status, 200)
        self.assertEqual(paid["order"]["status"], "PAID")
        status, queue = self.request("GET", "/api/staff/queue?window_id=%d" % order["window"]["id"])
        self.assertEqual(status, 200)
        self.assertIn(order_id, [item["id"] for item in queue["orders"]])
        status, ready = self.request("POST", "/api/orders/%d/ready" % order_id)
        self.assertEqual(status, 200)
        self.assertEqual(ready["order"]["status"], "READY")
        status, picked = self.request("POST", "/api/orders/%d/pickup" % order_id)
        self.assertEqual(status, 200)
        self.assertEqual(picked["order"]["status"], "PICKED")
        self.assertEqual(
            [event["status"] for event in picked["order"]["events"]],
            ["CREATED", "PAID", "READY", "PICKED"],
        )
        status, duplicate_pay = self.request("POST", "/api/orders/%d/pay" % order_id)
        self.assertEqual(status, 400)
        self.assertIn("error", duplicate_pay)
        status, overview = self.request("GET", "/api/analytics/overview")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(overview["orders_today"], 1)
        status, missing = self.request("GET", "/api/not-a-route")
        self.assertEqual(status, 404)
        self.assertIn("error", missing)

    def test_04_background_state_rules(self):
        conn = connect()
        try:
            dish = conn.execute("SELECT * FROM dishes ORDER BY id LIMIT 1").fetchone()
            now = 2000000000
            order = order_service.create(
                conn, "Advance Test", [{"dish_id": dish["id"], "qty": 1}], now=now
            )
            order_service.pay(conn, order["id"], now=now)
            order_service.advance(conn, now + 50)
            self.assertEqual(order_service.get(conn, order["id"], now + 50)["status"], "PREPARING")
            unpaid = order_service.create(
                conn, "Timeout Test", [{"dish_id": dish["id"], "qty": 1}], now=now
            )
            order_service.advance(conn, now + config.UNPAID_TIMEOUT_SECONDS + 1)
            self.assertEqual(order_service.get(conn, unpaid["id"])["status"], "CANCELLED")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
