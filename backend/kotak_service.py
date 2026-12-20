import re
import time
import logging
from datetime import datetime, date
from typing import List, Dict, Any, Optional
import requests
from bs4 import BeautifulSoup

from backend.sbi_service import get_db_connection, parse_tenure_days

logger = logging.getLogger("kotak_service")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
KOTAK_RETAIL_URL = "https://www.kotak.bank.in/bank/mailers/intrates/get_all_variable_data_latest.php?section=NRO_Term_Deposit"
KOTAK_BULK_URL = "https://www.kotak.bank.in/bank/mailers/intrates/get_all_variable_data_latest.php?section=NRO_Term_Deposit_1cr"

KOTAK_BULK_CATEGORIES = [
    (1, "5 Cr to < 10 Cr"),
    (2, "10 Cr to < 25 Cr"),
    (3, "25 Cr to < 100 Cr"),
    (4, "100 Cr to < 300 Cr"),
    (5, "300 Cr & Above"),
]


def init_kotak_bank():
    """Seed Kotak Mahindra Bank (private) into the banks table if not already present."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, bank_type FROM banks WHERE short_name = 'KOTAK'")
    row = cursor.fetchone()
    if not row:
        cursor.execute("""
        INSERT INTO banks (name, short_name, logo_url, website_url, bank_type, is_active)
        VALUES (
            'Kotak Mahindra Bank',
            'KOTAK',
            'https://upload.wikimedia.org/wikipedia/en/3/39/Kotak_Mahindra_Group_logo.svg',
            'https://www.kotak.bank.in',
            'private',
            1
        )
        """)
        conn.commit()
        logger.info("Seeded Kotak Mahindra Bank (private) into database.")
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


def _extract_doc_write_soup(text: str) -> BeautifulSoup:
    m = re.search(r"document\.write\((.*)\);?\s*$", text, re.DOTALL)
    html = m.group(1).strip().strip('"') if m else text
    return BeautifulSoup(html, "html.parser")


def _is_1yr_long_tenure(tenor_text: str) -> bool:
    t = tenor_text.lower().strip()
    return t.startswith("365 day") or t.startswith("1 year") or t.startswith("1 yr")


def scrape_kotak_long_term() -> List[Dict[str, Any]]:
    """
    Scrape Kotak Mahindra Bank FD interest rates across all original deposit slabs,
    keeping ONLY the long-term (1 Year / 365 Days & Above) Regular Callable rate.
    """
    logger.info("Scraping Kotak Mahindra Bank long-term FD rates...")
    headers = {
        "User-Agent": USER_AGENT,
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }
    ts = int(time.time())
    rates: List[Dict[str, Any]] = []

    # 1. Under 3 Cr & 3 Cr to < 5 Cr (NRO_Term_Deposit)
    try:
        r1 = requests.get(f"{KOTAK_RETAIL_URL}&_t={ts}", headers=headers, timeout=20)
        r1.raise_for_status()
        s1 = _extract_doc_write_soup(r1.text)
        for tr in s1.find_all("tr"):
            cols = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
            if len(cols) >= 3 and _is_1yr_long_tenure(cols[0]):
                min_d, max_d = parse_tenure_days(cols[0])
                r_under3 = parse_rate(cols[1])
                r_3to5 = parse_rate(cols[2])
                if r_under3 is not None:
                    rates.append({
                        "category": "Under 3 Cr",
                        "tenure_label": cols[0],
                        "tenure_min_days": max(min_d, 365),
                        "tenure_max_days": max_d,
                        "general_rate": r_under3,
                    })
                if r_3to5 is not None:
                    rates.append({
                        "category": "3 Cr to < 5 Cr",
                        "tenure_label": cols[0],
                        "tenure_min_days": max(min_d, 365),
                        "tenure_max_days": max_d,
                        "general_rate": r_3to5,
                    })
                break
    except Exception as e:
        logger.error("Error scraping Kotak retail/3-5 Cr rates: %s", e)

    # 2. >= 5 Cr Bulk slabs (NRO_Term_Deposit_1cr)
    try:
        r2 = requests.get(f"{KOTAK_BULK_URL}&_t={ts}", headers=headers, timeout=20)
        r2.raise_for_status()
        s2 = _extract_doc_write_soup(r2.text)
        for tr in s2.find_all("tr"):
            cols = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
            if len(cols) >= 6 and _is_1yr_long_tenure(cols[0]):
                min_d, max_d = parse_tenure_days(cols[0])
                for col_idx, cat in KOTAK_BULK_CATEGORIES:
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
    except Exception as e:
        logger.error("Error scraping Kotak >= 5 Cr bulk rates: %s", e)

    logger.info("Scraped %d long-term rates for Kotak Mahindra Bank", len(rates))
    return rates


def save_kotak_rates(rates: List[Dict[str, Any]]):
    """Save Kotak Mahindra Bank rates to SQLite database."""
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM banks WHERE short_name = 'KOTAK'")
    bank_row = cursor.fetchone()
    if not bank_row:
        logger.error("KOTAK bank record not found in database!")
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
    logger.info("Saved %d Kotak Mahindra Bank FD rates into database.", len(rates))


if __name__ == "__main__":
    init_kotak_bank()
    rates = scrape_kotak_long_term()
    save_kotak_rates(rates)
    print(f"Done! Scraped and stored {len(rates)} Kotak Mahindra Bank long-term rates.")
