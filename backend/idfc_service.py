import re
import time
import zlib
import logging
from datetime import datetime, date
from typing import List, Dict, Any, Optional
import requests
from bs4 import BeautifulSoup

from backend.sbi_service import get_db_connection, parse_tenure_days

logger = logging.getLogger("idfc_service")

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
IDFC_BASE_URL = "https://www.idfcfirst.bank.in"
IDFC_RETAIL_URL = f"{IDFC_BASE_URL}/personal-banking/deposits/fixed-deposit/fd-interest-rates"
IDFC_RATES_HUB_URL = f"{IDFC_BASE_URL}/interest-rate"

IDFC_SEC_II_SLABS = [
    "3 Cr to 10 Cr",
    "> 10 Cr to 27.50 Cr",
]

IDFC_SEC_IV_SLABS = [
    "> 27.50 Cr to 50.00 Cr",
    "> 50 Cr to 100 Cr",
    "> 100 Cr to 200 Cr",
    "> 200 Cr to 400 Cr",
    "> 400 Cr",
]


def init_idfc_bank():
    """Seed IDFC FIRST Bank (private) into the banks table if not already present."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, bank_type FROM banks WHERE short_name = 'IDFC'")
    row = cursor.fetchone()
    if not row:
        cursor.execute("""
        INSERT INTO banks (name, short_name, logo_url, website_url, bank_type, is_active)
        VALUES (
            'IDFC FIRST Bank',
            'IDFC',
            'https://upload.wikimedia.org/wikipedia/commons/3/3f/IDFC_First_Bank_logo.svg',
            'https://www.idfcfirst.bank.in',
            'private',
            1
        )
        """)
        conn.commit()
        logger.info("Seeded IDFC FIRST Bank (private) into database.")
    elif row["bank_type"] != "private":
        cursor.execute("UPDATE banks SET bank_type = 'private' WHERE id = ?", (row["id"],))
        conn.commit()
    conn.close()


def _normalize_date_str(raw: str) -> str:
    """Convert dates like '12th December 2026' or 'December 15, 2026' to YYYY-MM-DD."""
    cleaned = re.sub(r"(\d+)(st|nd|rd|th)\b", r"\1", raw.replace(",", ""), flags=re.I).strip()
    for fmt in ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return date.today().isoformat()


def _extract_pdf_streams_text(pdf_bytes: bytes) -> List[str]:
    """Decompress PDF FlateDecode streams and extract Tj/TJ text in reading order."""
    streams: List[str] = []
    for m in re.finditer(rb"stream\r?\n", pdf_bytes):
        start = m.end()
        end = pdf_bytes.find(b"endstream", start)
        if end == -1:
            continue
        raw = pdf_bytes[start:end].rstrip(b"\r\n")
        try:
            dec = zlib.decompress(raw)
        except Exception:
            dec = raw
        if b"BT" not in dec or (b"Tj" not in dec and b"TJ" not in dec):
            continue

        txt = dec.decode("latin1", errors="replace")
        parts_out: List[str] = []
        for tok_m in re.finditer(r"(\[[^\]]*\]\s*TJ|\([^)]*\)\s*Tj)", txt):
            tok = tok_m.group(1)
            if tok.endswith("TJ"):
                parts = [p.group(1) for p in re.finditer(r"\(([^)]*)\)", tok)]
                parts_out.append("".join(parts))
            else:
                parts_out.append(tok[1:tok.rfind(")")])
        cleaned = re.sub(r"\s+", " ", "".join(parts_out)).strip()
        if cleaned:
            streams.append(cleaned)
    return streams


def _scrape_retail_long_term() -> Optional[Dict[str, Any]]:
    """Scrape IDFC FIRST Bank Retail (< 3 Cr) 1 Year+ General Public FD rate."""
    resp = requests.get(f"{IDFC_RETAIL_URL}?_t={int(time.time())}", headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    for table in soup.find_all("table"):
        t_text = table.get_text(" ", strip=True).lower()
        if "less than" not in t_text or "3 crore" not in t_text:
            continue

        eff_date = date.today().isoformat()
        eff_m = re.search(r"w\.e\.f\.?\s*([0-9]{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+\s+[0-9]{4})", table.get_text(" ", strip=True), re.I)
        if eff_m:
            eff_date = _normalize_date_str(eff_m.group(1))

        for tr in table.find_all("tr"):
            cols = [" ".join(c.get_text().split()) for c in tr.find_all(["td", "th"])]
            if len(cols) >= 2:
                tenure_label = cols[0]
                low_t = tenure_label.lower()
                if "less than 1 year" in low_t or "< 1 year" in low_t:
                    continue
                min_d, max_d = parse_tenure_days(tenure_label)
                if min_d >= 365:
                    m_rate = re.search(r"(\d+\.\d+)\s*%", cols[1])
                    if m_rate:
                        return {
                            "category": "Under 3 Cr",
                            "tenure_label": tenure_label,
                            "tenure_min_days": min_d,
                            "tenure_max_days": max(max_d, 370) if "370" in low_t else max_d,
                            "general_rate": float(m_rate.group(1)),
                            "effective_date": eff_date,
                        }
    return None


def _find_bulk_pdf_url() -> str:
    """Dynamically locate the latest Bulk Deposit (>= 3 Cr) PDF URL from /interest-rate."""
    resp = requests.get(f"{IDFC_RATES_HUB_URL}?_t={int(time.time())}", headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if ".pdf" in href.lower() and ("3-cr" in href.lower() or "bulk" in href.lower()):
            return href if href.startswith("http") else f"{IDFC_BASE_URL}{href}"
    raise RuntimeError("Could not find IDFC FIRST Bank Bulk Deposit (>= 3 Cr) PDF link on /interest-rate")


def _parse_bulk_section_365(stream_text: str, slabs: List[str], eff_date: str) -> List[Dict[str, Any]]:
    """Extract the 365 - 399 days rates from a Callable Individual Bulk FD stream."""
    m = re.search(
        r"365\s*[-\u2013]?\s*399\s*days?\s+((?:\d+\.\d+%\s*)+)",
        stream_text,
        re.I,
    )
    if not m:
        return []
    pcts = re.findall(r"(\d+\.\d+)%", m.group(1))
    if len(pcts) < len(slabs):
        return []

    results: List[Dict[str, Any]] = []
    for slab, rate_str in zip(slabs, pcts[: len(slabs)]):
        results.append({
            "category": slab,
            "tenure_label": "365 - 399 days",
            "tenure_min_days": 365,
            "tenure_max_days": 399,
            "general_rate": float(rate_str),
            "effective_date": eff_date,
        })
    return results


def _scrape_bulk_long_term() -> List[Dict[str, Any]]:
    """Download and parse IDFC FIRST Bank Bulk Deposit (>= 3 Cr) Callable Individual rates."""
    pdf_url = _find_bulk_pdf_url()
    logger.info("Fetching IDFC FIRST Bank bulk PDF from %s", pdf_url)
    pdf_resp = requests.get(pdf_url, headers={"User-Agent": USER_AGENT}, timeout=45)
    pdf_resp.raise_for_status()
    if not pdf_resp.content.startswith(b"%PDF"):
        raise RuntimeError(f"IDFC bulk URL did not return a valid PDF: {pdf_url}")

    streams = _extract_pdf_streams_text(pdf_resp.content)
    eff_date = date.today().isoformat()
    for s in streams[:3]:
        m_eff = re.search(r"effective\s+([A-Za-z]+\s+\d{1,2},?\s+\d{4})", s, re.I)
        if m_eff:
            eff_date = _normalize_date_str(m_eff.group(1))
            break

    rates: List[Dict[str, Any]] = []
    found_sec_ii = False
    found_sec_iv = False

    for s in streams:
        low = s.lower()
        if "individual customers" not in low or "premature withdrawal is permitted" not in low or "not permitted" in low:
            continue
        if not found_sec_ii and ("(ii)" in low or "3 crore to 27.50 crore" in low):
            parsed = _parse_bulk_section_365(s, IDFC_SEC_II_SLABS, eff_date)
            if parsed:
                rates.extend(parsed)
                found_sec_ii = True
        elif not found_sec_iv and ("(iv)" in low or "above rs. 27.50 crore" in low):
            parsed = _parse_bulk_section_365(s, IDFC_SEC_IV_SLABS, eff_date)
            if parsed:
                rates.extend(parsed)
                found_sec_iv = True

    return rates


def scrape_idfc_long_term() -> List[Dict[str, Any]]:
    """
    Scrape IDFC FIRST Bank FD interest rates across all original deposit slabs,
    keeping ONLY the long-term (1 Year+) General Public Callable rate.
    """
    logger.info("Scraping IDFC FIRST Bank long-term FD rates...")
    rates: List[Dict[str, Any]] = []

    retail = _scrape_retail_long_term()
    if retail:
        rates.append(retail)
    else:
        logger.warning("Could not extract IDFC FIRST Bank Retail (< 3 Cr) long-term rate.")

    bulk = _scrape_bulk_long_term()
    if bulk and rates:
        # Align effective_date so /api/rates/latest (which groups by MAX(effective_date) per bank) returns all slabs
        rates[0]["effective_date"] = bulk[0]["effective_date"]
    rates.extend(bulk)

    logger.info("Extracted %d IDFC FIRST Bank long-term FD rates.", len(rates))
    return rates


def save_idfc_rates(rates: List[Dict[str, Any]]):
    """Persist IDFC FIRST Bank long-term FD rates to fd_rates.db."""
    init_idfc_bank()
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM banks WHERE short_name = 'IDFC'")
    bank_id = cursor.fetchone()["id"]

    start_time = datetime.now()
    try:
        if not rates:
            raise ValueError("No IDFC FIRST Bank FD rates extracted; aborting overwrite.")

        cursor.execute("DELETE FROM fd_rates WHERE bank_id = ?", (bank_id,))

        for r in rates:
            cursor.execute("""
            INSERT INTO fd_rates (
                bank_id, category, tenure_label, tenure_min_days,
                tenure_max_days, general_rate, senior_citizen_rate, effective_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                bank_id,
                r["category"],
                r["tenure_label"],
                r["tenure_min_days"],
                r["tenure_max_days"],
                r["general_rate"],
                None,
                r["effective_date"],
            ))

        duration = (datetime.now() - start_time).total_seconds()
        cursor.execute("""
        INSERT INTO scrape_logs (bank_id, status, duration_seconds)
        VALUES (?, 'SUCCESS', ?)
        """, (bank_id, duration))
        conn.commit()
        logger.info("Saved %d IDFC FIRST Bank rates to database.", len(rates))
    except Exception as e:
        conn.rollback()
        duration = (datetime.now() - start_time).total_seconds()
        cursor.execute("""
        INSERT INTO scrape_logs (bank_id, status, error_message, duration_seconds)
        VALUES (?, 'FAILED', ?, ?)
        """, (bank_id, str(e), duration))
        conn.commit()
        logger.error("Failed to save IDFC FIRST Bank rates: %s", e)
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    extracted = scrape_idfc_long_term()
    for item in extracted:
        print(item)
    save_idfc_rates(extracted)
