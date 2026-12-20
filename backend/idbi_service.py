import re
import time
import logging
from datetime import datetime, date
from typing import List, Dict, Any, Optional
import requests
from bs4 import BeautifulSoup

from backend.sbi_service import get_db_connection, parse_tenure_days

logger = logging.getLogger("idbi_service")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
IDBI_RATES_URL = "https://www.idbi.bank.in/interest-rates.aspx"

IDBI_BULK_CATEGORIES = [
    (1, "3 Cr to 7.5 Cr"),
    (2, "Above 7.5 Cr to 10 Cr"),
    (3, "Above 10 Cr to 50 Cr"),
    (4, "Above 50 Cr to 100 Cr"),
    (5, "Above 100 Cr to 200 Cr"),
    (6, "Above 200 Cr to 500 Cr"),
    (7, "Above 500 Cr"),
]


def init_idbi_bank():
    """Seed IDBI Bank (private) into the banks table if not already present."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, bank_type FROM banks WHERE short_name = 'IDBI'")
    row = cursor.fetchone()
    if not row:
        cursor.execute("""
        INSERT INTO banks (name, short_name, logo_url, website_url, bank_type, is_active)
        VALUES (
            'IDBI Bank',
            'IDBI',
            'https://upload.wikimedia.org/wikipedia/en/6/6b/IDBI_Bank_Logo.svg',
            'https://www.idbi.bank.in',
            'private',
            1
        )
        """)
        conn.commit()
        logger.info("Seeded IDBI Bank (private) into database.")
    elif row["bank_type"] != "private":
        cursor.execute("UPDATE banks SET bank_type = 'private' WHERE id = ?", (row["id"],))
        conn.commit()
    conn.close()


def parse_rate(val: str) -> Optional[float]:
    if not val:
        return None
    val = val.replace("*", "").replace("%", "").strip()
    match = re.search(r"(\d+\.?\d*)", val)
    return float(match.group(1)) if match else None


def scrape_idbi_long_term() -> List[Dict[str, Any]]:
    """
    Scrape IDBI Bank FD interest rates across all original deposit slabs,
    keeping ONLY the long-term (1 Year) General Customer Callable rate.
    """
    logger.info("Scraping IDBI Bank long-term FD rates from %s", IDBI_RATES_URL)
    headers = {
        "User-Agent": USER_AGENT,
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }
    resp = requests.get(f"{IDBI_RATES_URL}?_t={int(time.time())}", headers=headers, timeout=45)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    rates: List[Dict[str, Any]] = []
    found_retail = False
    found_bulk = False

    for table in soup.find_all("table"):
        table_text = table.get_text(" ", strip=True).lower()

        # 1. Retail Term Deposits (< 3 Cr)
        if not found_retail and "retail term deposits (< 3 cr)" in table_text:
            for tr in table.find_all("tr"):
                cols = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
                if len(cols) >= 2 and cols[0].strip().lower() == "1 year":
                    rate_val = parse_rate(cols[1])
                    if rate_val is not None:
                        min_d, max_d = parse_tenure_days(cols[0])
                        rates.append({
                            "category": "Under 3 Cr",
                            "tenure_label": cols[0],
                            "tenure_min_days": max(min_d, 365),
                            "tenure_max_days": max_d,
                            "general_rate": rate_val,
                        })
                        found_retail = True
                        break

        # 2. Card rates for Callable Bulk Term Deposits (BTD)
        if not found_bulk and "card rates for callable bulk term deposits" in table_text:
            for tr in table.find_all("tr"):
                cols = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
                if len(cols) >= 8 and cols[0].strip().lower() == "1 year":
                    min_d, max_d = parse_tenure_days(cols[0])
                    for col_idx, cat in IDBI_BULK_CATEGORIES:
                        rate_val = parse_rate(cols[col_idx])
                        if rate_val is not None:
                            rates.append({
                                "category": cat,
                                "tenure_label": cols[0],
                                "tenure_min_days": max(min_d, 365),
                                "tenure_max_days": max_d,
                                "general_rate": rate_val,
                            })
                    found_bulk = True
                    break

        if found_retail and found_bulk:
            break

    logger.info("Scraped %d long-term rates for IDBI Bank", len(rates))
    return rates


def save_idbi_rates(rates: List[Dict[str, Any]]):
    """Save IDBI Bank rates to SQLite database."""
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM banks WHERE short_name = 'IDBI'")
    bank_row = cursor.fetchone()
    if not bank_row:
        logger.error("IDBI bank record not found in database!")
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
    """, (bank_id, "success" if rates else "empty", None if rates else "No rates extracted", now, 2.0))

    conn.commit()
    conn.close()
    logger.info("Saved %d IDBI Bank FD rates into database.", len(rates))


if __name__ == "__main__":
    init_idbi_bank()
    rates = scrape_idbi_long_term()
    save_idbi_rates(rates)
    print(f"Done! Scraped and stored {len(rates)} IDBI Bank long-term rates.")
