import json
import os
import socket
import threading
import logging
import urllib3.util.connection as urllib3_cn
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from datetime import datetime, date

# Render containers lack outbound IPv6 routing; force IPv4 to avoid [Errno 101] Network is unreachable
urllib3_cn.allowed_gai_family = lambda: socket.AF_INET

from backend.sbi_service import (
    get_db_connection,
    scrape_all_categories as scrape_sbi,
    save_sbi_rates,
    init_db
)
from backend.bob_service import (
    init_bob_bank,
    scrape_bob_all_categories as scrape_bob,
    save_bob_rates
)
from backend.ubi_service import (
    init_ubi_bank,
    scrape_ubi_all_categories as scrape_ubi,
    save_ubi_rates
)
from backend.pnb_service import (
    init_pnb_bank,
    scrape_pnb_all_categories as scrape_pnb,
    save_pnb_rates
)
from backend.ib_service import (
    init_ib_bank,
    scrape_ib_all_categories as scrape_ib,
    save_ib_rates
)
from backend.hdfc_service import (
    init_hdfc_bank,
    scrape_hdfc_long_term as scrape_hdfc,
    save_hdfc_rates
)
from backend.icici_service import (
    init_icici_bank,
    scrape_icici_long_term as scrape_icici,
    save_icici_rates
)
from backend.kotak_service import (
    init_kotak_bank,
    scrape_kotak_long_term as scrape_kotak,
    save_kotak_rates
)
from backend.indusind_service import (
    init_indusind_bank,
    scrape_indusind_long_term as scrape_indusind,
    save_indusind_rates
)
from backend.idbi_service import (
    init_idbi_bank,
    scrape_idbi_long_term as scrape_idbi,
    save_idbi_rates
)
from backend.yes_service import (
    init_yes_bank,
    scrape_yes_long_term as scrape_yes,
    save_yes_rates
)
from backend.idfc_service import (
    init_idfc_bank,
    scrape_idfc_long_term as scrape_idfc,
    save_idfc_rates
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("server")

HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", 8000))
FRONTEND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend")
_scrape_lock = threading.Lock()
_db_write_lock = threading.Lock()


def _refresh_if_stale_async():
    """Trigger a non-blocking background scrape if today's rates are not yet in the DB."""
    if not _scrape_lock.acquire(blocking=False):
        return

    def _worker():
        try:
            logger.info("Detected stale rates (< today); refreshing in background...")
            scrape_and_save_all()
        finally:
            _scrape_lock.release()

    threading.Thread(target=_worker, daemon=True).start()


def scrape_and_save_all():
    """Scrapes and saves rates for all supported institutions concurrently."""
    tasks = [
        ("SBI", scrape_sbi, save_sbi_rates),
        ("BOB", scrape_bob, save_bob_rates),
        ("UBI", scrape_ubi, save_ubi_rates),
        ("PNB", scrape_pnb, save_pnb_rates),
        ("INDB", scrape_ib, save_ib_rates),
        ("HDFC", scrape_hdfc, save_hdfc_rates),
        ("ICICI", scrape_icici, save_icici_rates),
        ("KOTAK", scrape_kotak, save_kotak_rates),
        ("INDUSIND", scrape_indusind, save_indusind_rates),
        ("IDBI", scrape_idbi, save_idbi_rates),
        ("YES", scrape_yes, save_yes_rates),
        ("IDFC", scrape_idfc, save_idfc_rates),
    ]
    counts = {name: 0 for name, _, _ in tasks}

    def _run_one(name, scrape_fn, save_fn):
        rates = scrape_fn()
        with _db_write_lock:
            save_fn(rates)
        return len(rates)

    with ThreadPoolExecutor(max_workers=len(tasks)) as executor:
        future_map = {
            executor.submit(_run_one, name, s_fn, sv_fn): name
            for name, s_fn, sv_fn in tasks
        }
        for future in as_completed(future_map):
            name = future_map[future]
            try:
                counts[name] = future.result()
            except Exception as e:
                logger.error("%s scrape failed: %s", name, e)

    return tuple(counts[name] for name, _, _ in tasks)


class FDRateServer(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=FRONTEND_DIR, **kwargs)

    def _send_json(self, data, status=200):
        body = json.dumps(data, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query_params = parse_qs(parsed.query)

        if path == "/api/categories":
            bank_filter = query_params.get("bank", [None])[0]
            conn = get_db_connection()
            if bank_filter and bank_filter != "All":
                rows = conn.execute(
                    """
                    SELECT DISTINCT f.category
                    FROM fd_rates f
                    JOIN banks b ON b.id = f.bank_id
                    WHERE b.short_name = ?
                    ORDER BY f.id ASC
                    """,
                    (bank_filter,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT DISTINCT category FROM fd_rates ORDER BY id ASC"
                ).fetchall()
            conn.close()
            categories = ["All"] + [r["category"] for r in rows]
            self._send_json(categories)
            return

        elif path == "/api/banks":
            conn = get_db_connection()
            rows = conn.execute("SELECT id, name, short_name, logo_url, website_url, bank_type, is_active FROM banks WHERE is_active = 1 ORDER BY id").fetchall()
            banks = [dict(r) for r in rows]
            conn.close()
            self._send_json(banks)
            return

        elif path == "/api/rates/latest" or path == "/api/rates":
            conn = get_db_connection()
            category_filter = query_params.get("category", [None])[0]
            bank_filter = query_params.get("bank", [None])[0]

            latest_date_row = conn.execute("SELECT MAX(effective_date) FROM fd_rates").fetchone()
            latest_date = latest_date_row[0] if latest_date_row else None
            if not latest_date or latest_date < date.today().isoformat():
                _refresh_if_stale_async()

            where_clauses = [
                "f.effective_date = (SELECT MAX(f2.effective_date) FROM fd_rates f2 WHERE f2.bank_id = f.bank_id)"
            ]
            params = []
            if category_filter and category_filter != "All":
                where_clauses.append("f.category = ?")
                params.append(category_filter)
            if bank_filter and bank_filter != "All":
                where_clauses.append("b.short_name = ?")
                params.append(bank_filter)

            where_sql = "WHERE " + " AND ".join(where_clauses)

            query = f"""
                SELECT 
                    f.id, f.bank_id, b.name as bank_name, b.short_name as bank_short_name,
                    b.bank_type as bank_type,
                    f.category, f.tenure_label, f.tenure_min_days, f.tenure_max_days,
                    f.general_rate, f.senior_citizen_rate, f.effective_date, f.scraped_at
                FROM fd_rates f
                JOIN banks b ON b.id = f.bank_id
                {where_sql}
                ORDER BY b.short_name ASC, f.id ASC
            """
            rows = conn.execute(query, params).fetchall()
            rates = [dict(r) for r in rows]
            conn.close()
            self._send_json(rates)
            return

        elif path == "/api/stats":
            conn = get_db_connection()
            bank_count = conn.execute("SELECT COUNT(DISTINCT bank_id) FROM fd_rates").fetchone()[0]
            category_count = conn.execute("SELECT COUNT(DISTINCT category) FROM fd_rates").fetchone()[0]
            max_rate_row = conn.execute("""
                SELECT f.general_rate, f.category, f.tenure_label, b.name as bank_name, b.short_name as bank_short_name
                FROM fd_rates f JOIN banks b ON b.id = f.bank_id 
                ORDER BY f.general_rate DESC LIMIT 1
            """).fetchone()
            
            latest_log = conn.execute("SELECT scraped_at, status FROM scrape_logs ORDER BY id DESC LIMIT 1").fetchone()
            conn.close()

            stats = {
                "banks_tracked": bank_count,
                "categories_tracked": category_count,
                "highest_general_rate": max_rate_row["general_rate"] if max_rate_row else None,
                "best_bank": max_rate_row["bank_short_name"] if max_rate_row else None,
                "best_category": max_rate_row["category"] if max_rate_row else None,
                "best_tenure": max_rate_row["tenure_label"] if max_rate_row else None,
                "last_scraped_at": latest_log["scraped_at"] if latest_log else datetime.now().isoformat(),
                "last_status": latest_log["status"] if latest_log else "active"
            }
            self._send_json(stats)
            return

        elif path == "/api/scrape/logs":
            conn = get_db_connection()
            rows = conn.execute("""
                SELECT l.id, b.name as bank_name, l.status, l.error_message, l.scraped_at, l.duration_seconds
                FROM scrape_logs l
                JOIN banks b ON b.id = l.bank_id
                ORDER BY l.id DESC LIMIT 10
            """).fetchall()
            logs = [dict(r) for r in rows]
            conn.close()
            self._send_json(logs)
            return

        if path == "/" or not os.path.exists(os.path.join(FRONTEND_DIR, path.lstrip("/"))):
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/scrape/trigger":
            logger.info("Manual scrape triggered via API for all banks")
            try:
                sbi_c, bob_c, ubi_c, pnb_c, ib_c, hdfc_c, icici_c, kotak_c, indusind_c, idbi_c, yes_c, idfc_c = scrape_and_save_all()
                self._send_json({
                    "status": "success",
                    "message": f"Successfully scraped {sbi_c} SBI, {bob_c} BoB, {ubi_c} UBI, {pnb_c} PNB, {ib_c} Indian Bank, {hdfc_c} HDFC, {icici_c} ICICI, {kotak_c} Kotak, {indusind_c} IndusInd, {idbi_c} IDBI, {yes_c} Yes Bank, and {idfc_c} IDFC FIRST rates",
                    "scraped_at": datetime.now().isoformat(),
                    "total_count": sbi_c + bob_c + ubi_c + pnb_c + ib_c + hdfc_c + icici_c + kotak_c + indusind_c + idbi_c + yes_c + idfc_c
                })
            except Exception as e:
                logger.error("Scraping failed: %s", str(e))
                self._send_json({"status": "failed", "error": str(e)}, status=500)
            return

        self.send_error(404, "Not Found")


def run_scheduler():
    import time
    logger.info("Daily background scraper scheduler started.")
    while True:
        time.sleep(6 * 3600)
        try:
            logger.info("Automatic scheduled scrape running for all banks...")
            scrape_and_save_all()
        except Exception as e:
            logger.error("Scheduled scrape failed: %s", e)


def main():
    init_db()
    init_bob_bank()
    init_ubi_bank()
    init_pnb_bank()
    init_ib_bank()
    init_hdfc_bank()
    init_icici_bank()
    init_kotak_bank()
    init_indusind_bank()
    init_idbi_bank()
    init_yes_bank()
    init_idfc_bank()

    conn = get_db_connection()
    row = conn.execute("SELECT COUNT(*), MAX(effective_date) FROM fd_rates").fetchone()
    count, max_date = row[0], row[1]
    conn.close()

    if count == 0 or not max_date or max_date < date.today().isoformat():
        logger.info("DB empty or stale (latest=%s). Starting background parallel scrape...", max_date)
        _refresh_if_stale_async()

    t = threading.Thread(target=run_scheduler, daemon=True)
    t.start()

    logger.info(f"Server starting on http://localhost:{PORT}")
    server = HTTPServer((HOST, PORT), FDRateServer)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Server stopped.")


if __name__ == "__main__":
    main()
