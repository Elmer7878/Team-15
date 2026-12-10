"""Entry point for the Team 15 canteen demo."""

import argparse
import sys

from canteen import config, http_server, seed
from canteen.db import connect, init_db


def bootstrap(reset=False):
    init_db(reset=reset)
    conn = connect()
    try:
        count = conn.execute("SELECT COUNT(*) FROM windows").fetchone()[0]
        if count == 0:
            print("Seeding demo data ...")
            total = seed.seed_all(conn)
            seed.seed_live_queue(conn)
            dishes = conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0]
            print(
                "  %d windows, %d dishes, %d orders in history"
                % (len(seed.WINDOWS), dishes, total)
            )
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Canteen Smart Ordering System - Team 15")
    parser.add_argument("--reset", action="store_true", help="rebuild the database")
    parser.add_argument("--port", type=int, default=config.PORT, help="port to listen on")
    parser.add_argument("--host", default=config.HOST)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    bootstrap(reset=args.reset)
    config.PORT = args.port
    try:
        http_server.serve(args.host, args.port)
    except OSError as exc:
        print(
            "Cannot start on %s:%s (%s). Try: python run.py --port 8766"
            % (args.host, args.port, exc)
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
