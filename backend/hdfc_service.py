import re
import time
import logging
from datetime import datetime, date
from typing import List, Dict, Any, Optional
import requests
from bs4 import BeautifulSoup

from backend.sbi_service import get_db_connection, parse_tenure_days

logger = logging.getLogger("hdfc_service")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
HDFC_FD_URL = "https://www.hdfc.bank.in/fixed-deposit/fd-interest-rate"

HDFC_BULK_CATEGORIES = [
    (1, "5 Cr to < 5.25 Cr"),
    (2, "5.25 Cr to < 5.50 Cr"),
    (3, "5.50 Cr to < 24.75 Cr"),
    (4, "24.75 Cr to < 25 Cr"),
    (5, "25 Cr to < 50 Cr"),
    (6, "50 Cr to < 100 Cr"),
    (7, "100 Cr to < 200 Cr"),
    (8, "200 Cr to < 300 Cr"),
    (9, "300 Cr to < 400 Cr"),
    (10, "400 Cr to < 500 Cr"),
    (11, "500 Cr to < 1000 Cr"),
    (12, "1000 Cr & Above"),
]


def init_hdfc_bank():
    """Seed HDFC Bank (private) into the banks table if not already present."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, bank_type FROM banks WHERE short_name = 'HDFC'")
    row = cursor.fetchone()
    if not row:
        cursor.execute("""
        INSERT INTO banks (name, short_name, logo_url, website_url, bank_type, is_active)
        VALUES (
            'HDFC Bank',
            'HDFC',
            'https://upload.wikimedia.org/wikipedia/commons/2/28/HDFC_Bank_Logo.svg',
            'https://www.hdfc.bank.in',
            'private',
            1
        )
        """)
        conn.commit()
        logger.info("Seeded HDFC Bank (private) into database.")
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


def _is_1yr_long_tenure(tenor_text: str) -> bool:
    t = tenor_text.lower().strip()
    return t.startswith("1 year") or t.startswith("1 yr")


def scrape_hdfc_long_term() -> List[Dict[str, Any]]:
    """
    Scrape HDFC Bank FD interest rates across all original deposit slabs,
    keeping ONLY the long-term (1 Year & Above) rate per category.
    """
    logger.info("Scraping HDFC Bank long-term FD rates from %s", HDFC_FD_URL)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-IN,en;q=0.9",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }
    resp = requests.get(f"{HDFC_FD_URL}?_t={int(time.time())}", headers=headers, timeout=25)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    tables = soup.find_all("table")

    rates: List[Dict[str, Any]] = []

    # Table 0: Under 3 Cr (< 3 Crore)
    if len(tables) >= 1:
        for tr in tables[0].find_all("tr"):
            cols = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
            if len(cols) >= 2 and _is_1yr_long_tenure(cols[0]):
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
                    break

    # Table 1: 3 Cr to < 5 Cr (>= 3 Crore to < 5 Crores)
    if len(tables) >= 2:
        for tr in tables[1].find_all("tr"):
            cols = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
            if len(cols) >= 2 and _is_1yr_long_tenure(cols[0]):
                rate_val = parse_rate(cols[1])
                if rate_val is not None:
                    min_d, max_d = parse_tenure_days(cols[0])
                    rates.append({
                        "category": "3 Cr to < 5 Cr",
                        "tenure_label": cols[0],
                        "tenure_min_days": max(min_d, 365),
                        "tenure_max_days": max_d,
                        "general_rate": rate_val,
                    })
                    break

    # Table 2: >= 5 Cr (12 original bulk slabs)
    if len(tables) >= 3:
        for tr in tables[2].find_all("tr"):
            cols = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
            if len(cols) >= 13 and _is_1yr_long_tenure(cols[0]):
                min_d, max_d = parse_tenure_days(cols[0])
                for col_idx, cat in HDFC_BULK_CATEGORIES:
                    rate_val = parse_rate(cols[col_idx])
                    if rate_val is not None:
                        rates.append({
                            "category": cat,
                            "tenure_label": cols[0],
                            "tenure_min_days": max(min_d, 365),
                            "tenure_max_days": max_d,
                            "general_rate": rate_val,
                        })
                break

    logger.info("Scraped %d long-term rates for HDFC Bank", len(rates))
    return rates


def save_hdfc_rates(rates: List[Dict[str, Any]]):
    """Save HDFC Bank rates to SQLite database."""
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM banks WHERE short_name = 'HDFC'")
    bank_row = cursor.fetchone()
    if not bank_row:
        logger.error("HDFC bank record not found in database!")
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
    """, (bank_id, "success" if rates else "empty", None if rates else "No rates extracted", now, 1.5))

    conn.commit()
    conn.close()
    logger.info("Saved %d HDFC Bank FD rates into database.", len(rates))


if __name__ == "__main__":
    init_hdfc_bank()
    rates = scrape_hdfc_long_term()
    save_hdfc_rates(rates)
    print(f"Done! Scraped and stored {len(rates)} HDFC Bank long-term rates.")
