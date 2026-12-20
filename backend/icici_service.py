import re
import time
import logging
from datetime import datetime, date
from typing import List, Dict, Any
import requests

from backend.sbi_service import get_db_connection, parse_tenure_days

logger = logging.getLogger("icici_service")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
ICICI_TABS_URL = "https://www.icici.bank.in/content/dam/icicibank-revamp/deposits/fixed-deposits/json/fd-interest-rate-tabs.json"
ICICI_DATA_URL = "https://www.icici.bank.in/content/dam/icicibank-revamp/deposits/fixed-deposits/json/fd-interest-rate.json"


def init_icici_bank():
    """Seed ICICI Bank (private) into the banks table if not already present."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, bank_type FROM banks WHERE short_name = 'ICICI'")
    row = cursor.fetchone()
    if not row:
        cursor.execute("""
        INSERT INTO banks (name, short_name, logo_url, website_url, bank_type, is_active)
        VALUES (
            'ICICI Bank',
            'ICICI',
            'https://upload.wikimedia.org/wikipedia/commons/1/12/ICICI_Bank_Logo.svg',
            'https://www.icici.bank.in',
            'private',
            1
        )
        """)
        conn.commit()
        logger.info("Seeded ICICI Bank (private) into database.")
    elif row["bank_type"] != "private":
        cursor.execute("UPDATE banks SET bank_type = 'private' WHERE id = ?", (row["id"],))
        conn.commit()
    conn.close()


def _normalize_icici_category(label: str) -> str:
    """Clean ICICI tab label into a readable category string while preserving original bounds."""
    clean = label.replace("₹", "").strip().rstrip(".")
    low = clean.lower()
    if low.startswith("less than"):
        return clean.replace("Less than ", "Under ")
    if "-" in clean:
        parts = [p.strip() for p in clean.split("-", 1)]
        if len(parts) == 2:
            left = parts[0] if "cr" in parts[0].lower() else f"{parts[0]} Cr"
            return f"{left} to {parts[1]}"
    return clean


def scrape_icici_long_term() -> List[Dict[str, Any]]:
    """
    Scrape ICICI Bank FD interest rates across all original deposit slabs,
    keeping ONLY the long-term (1 Year & Above) General Citizen Callable rate (c1).
    """
    logger.info("Scraping ICICI Bank long-term FD rates from official JSON endpoints...")
    headers = {
        "User-Agent": USER_AGENT,
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }
    ts = int(time.time())
    tabs_resp = requests.get(f"{ICICI_TABS_URL}?_t={ts}", headers=headers, timeout=20)
    tabs_resp.raise_for_status()
    data_resp = requests.get(f"{ICICI_DATA_URL}?_t={ts}", headers=headers, timeout=20)
    data_resp.raise_for_status()

    tabs_json = tabs_resp.json()
    data_json = data_resp.json()

    btns = [b for b in tabs_json.get("interestBtns", []) if b.get("value") != "popular"]
    buckets = data_json.get("interestData", [])

    rates: List[Dict[str, Any]] = []
    for btn, rows in zip(btns, buckets):
        category_name = _normalize_icici_category(btn.get("label", ""))
        for row in rows:
            tenor = str(row.get("tenure", "")).strip()
            t_low = tenor.lower()
            if t_low.startswith("1 year") or t_low.startswith("1 yr"):
                rate_val = row.get("c1")
                if rate_val is not None:
                    min_d, max_d = parse_tenure_days(tenor)
                    rates.append({
                        "category": category_name,
                        "tenure_label": tenor,
                        "tenure_min_days": max(min_d, 365),
                        "tenure_max_days": max_d,
                        "general_rate": float(rate_val),
                    })
                break

    logger.info("Scraped %d long-term rates for ICICI Bank", len(rates))
    return rates


def save_icici_rates(rates: List[Dict[str, Any]]):
    """Save ICICI Bank rates to SQLite database."""
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM banks WHERE short_name = 'ICICI'")
    bank_row = cursor.fetchone()
    if not bank_row:
        logger.error("ICICI bank record not found in database!")
        conn.close()
        return

    bank_id = bank_row["id"]
    today = date.today().isoformat()
    now = datetime.now().isoformat()

    cursor.execute("DELETE FROM fd_rates WHERE bank_id = ? AND effective_date = ?", (bank_id, today))

    for r in rates:
        cursor.execute("""
        INSERT INTO fd_rates (bank_id, category, tenure_label, tenure_min_days, tenure_max_days, general_rate, senior_citizen_rate, effective_date, scraped_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            bank_id,
            r["category"],
            r["tenure_label"],
            r["tenure_min_days"],
            r["tenure_max_days"],
            r["general_rate"],
            None,
            today,
            now,
        ))

    cursor.execute("""
    INSERT INTO scrape_logs (bank_id, status, error_message, scraped_at, duration_seconds)
    VALUES (?, ?, ?, ?, ?)
    """, (bank_id, "success" if rates else "empty", None if rates else "No rates extracted", now, 1.0))

    conn.commit()
    conn.close()
    logger.info("Saved %d ICICI Bank FD rates into database.", len(rates))


if __name__ == "__main__":
    init_icici_bank()
    rates = scrape_icici_long_term()
    save_icici_rates(rates)
    print(f"Done! Scraped and stored {len(rates)} ICICI Bank long-term rates.")
