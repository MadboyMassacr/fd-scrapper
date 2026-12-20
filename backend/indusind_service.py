import re
import time
import logging
import zlib
from collections import defaultdict
from datetime import datetime, date
from typing import List, Dict, Any, Optional
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

from backend.sbi_service import get_db_connection, parse_tenure_days

logger = logging.getLogger("indusind_service")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
INDUSIND_RETAIL_URL = "https://www.indusind.bank.in/in/en/personal/fixed-deposit-interest-rate.html"
INDUSIND_RATES_URL = "https://www.indusind.bank.in/in/en/personal/rates.html"
INDUSIND_DEFAULT_BULK_PDF = (
    "https://www.indusind.bank.in/content/dam/indusind-corporate/interest-rates/"
    "withdrawable-fixed-deposit-rate-applicable-to-retail-clients-individuals-nro-nre.pdf"
)

INDUSIND_BULK_CATEGORIES = [
    "3 Cr to < 5 Cr",
    "5 Cr to < 10 Cr",
    "10 Cr to < 25 Cr",
    "25 Cr to < 50 Cr",
    "50 Cr to < 75 Cr",
    "75 Cr to < 100 Cr",
    "100 Cr to < 150 Cr",
    "150 Cr to < 300 Cr",
    "300 Cr to < 500 Cr",
    "500 Cr to < 1000 Cr",
    "1000 Cr & Above",
]


def init_indusind_bank():
    """Seed IndusInd Bank (private) into the banks table if not already present."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, bank_type FROM banks WHERE short_name = 'INDUSIND'")
    row = cursor.fetchone()
    if not row:
        cursor.execute("""
        INSERT INTO banks (name, short_name, logo_url, website_url, bank_type, is_active)
        VALUES (
            'IndusInd Bank',
            'INDUSIND',
            'https://upload.wikimedia.org/wikipedia/commons/4/45/IndusInd_Bank_SVG_Logo.svg',
            'https://www.indusind.bank.in',
            'private',
            1
        )
        """)
        conn.commit()
        logger.info("Seeded IndusInd Bank (private) into database.")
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


def _build_per_font_cmaps(raw_pdf: bytes) -> dict[str, dict[str, str]]:
    """Build per-font ToUnicode CMap lookups (/F1 -> cmap, /F2 -> cmap, ...)."""
    obj_bodies = {
        int(m.group(1)): m.group(2)
        for m in re.finditer(rb"(\d+)\s+\d+\s+obj\b(.*?)\bendobj", raw_pdf, re.DOTALL)
    }
    cmaps_by_obj: dict[int, dict[str, str]] = {}
    for obj_id, body in obj_bodies.items():
        sm = re.search(rb"stream[\r\n]+(.*?)[\r\n]+endstream", body, re.DOTALL)
        if not sm:
            continue
        for loader in (zlib.decompress, lambda b: b):
            try:
                dec = loader(sm.group(1)).decode("latin1", errors="ignore")
            except Exception:
                continue
            if "beginbfchar" not in dec and "beginbfrange" not in dec:
                continue
            cm: dict[str, str] = {}
            for block in re.findall(r"beginbfchar(.*?)endbfchar", dec, re.DOTALL):
                for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
                    cm[src.upper()] = bytes.fromhex(dst).decode("utf-16-be", errors="ignore")
            for block in re.findall(r"beginbfrange(.*?)endbfrange", dec, re.DOTALL):
                for st, en, dst in re.findall(
                    r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block
                ):
                    s_i, e_i, d_i = int(st, 16), int(en, 16), int(dst, 16)
                    for off in range(e_i - s_i + 1):
                        cm[f"{s_i + off:04X}"] = chr(d_i + off)
            cmaps_by_obj[obj_id] = cm
            break

    font_cmap: dict[str, dict[str, str]] = {}
    for _, body in obj_bodies.items():
        for fname, fobj in re.findall(rb"/(F\d+)\s+(\d+)\s+0\s+R", body):
            fbody = obj_bodies.get(int(fobj), b"")
            tu = re.search(rb"/ToUnicode\s+(\d+)\s+0\s+R", fbody)
            if tu and int(tu.group(1)) in cmaps_by_obj:
                font_cmap[fname.decode()] = cmaps_by_obj[int(tu.group(1))]
    return font_cmap


def _decode_tj_cells(bt_block: str, cm: dict[str, str]) -> list[str]:
    """Decode TJ/Tj array splitting on large negative kerning (column gaps > 500 units)."""
    cells: list[str] = []
    current: list[str] = []
    for token in re.finditer(r"<([0-9A-Fa-f]+)>|(-?\d+(?:\.\d+)?)", bt_block):
        if token.group(1):
            hx = token.group(1)
            for k in range(0, len(hx), 4):
                current.append(cm.get(hx[k : k + 4].upper(), ""))
        elif token.group(2):
            num = float(token.group(2))
            if num < -500 and current:
                val = "".join(current).strip()
                if val:
                    cells.append(val)
                current = []
    if current:
        val = "".join(current).strip()
        if val:
            cells.append(val)
    return cells


def _parse_indusind_bulk_pdf(pdf_bytes: bytes) -> List[Dict[str, Any]]:
    """
    Parse IndusInd Bank's Withdrawable Bulk FD PDF using per-font ToUnicode CMaps.
    Extracts the 365 days to < 1 Year 3 Months (1 Year) row across all 11 bulk slabs.
    """
    font_cmap = _build_per_font_cmaps(pdf_bytes)
    if not font_cmap:
        logger.warning("No per-font ToUnicode CMap found in IndusInd PDF.")
        return []

    streams = re.findall(b"stream[\r\n]+(.*?)[\r\n]+endstream", pdf_bytes, re.DOTALL)
    rows_by_y: dict[float, list[tuple[float, str, list[str]]]] = defaultdict(list)

    for s in streams:
        try:
            dec = zlib.decompress(s).decode("latin1", errors="ignore")
        except Exception:
            continue
        if "BT" not in dec or "Tm" not in dec:
            continue
        for block in re.findall(r"BT\s*(.*?)\s*ET", dec, re.DOTALL):
            tm = re.search(r"([\d\.]+)\s+([\d\.]+)\s+Tm", block)
            tf = re.search(r"/(F\d+)\s+[\d\.]+\s+Tf", block)
            if not tm:
                continue
            x, y = float(tm.group(1)), float(tm.group(2))
            cm = font_cmap.get(tf.group(1), {}) if tf else {}
            cells = _decode_tj_cells(block, cm)
            txt = " ".join(cells).strip()
            if txt:
                rows_by_y[round(y, 0)].append((x, txt, cells))

    # Look for the '365days' / '1 Year' long-term row (Y ~ 560-561)
    rates: List[Dict[str, Any]] = []
    for y in sorted(rows_by_y.keys()):
        cols = sorted(rows_by_y[y], key=lambda c: c[0])
        left_txt = " ".join(txt for x, txt, _ in cols if x < 400).lower()
        if "365" in left_txt and "day" in left_txt:
            # Rate cells sit at X >= 400
            rate_cells: list[str] = []
            for x, _, cells in cols:
                if x >= 400:
                    rate_cells.extend(cells)
            col_values = [parse_rate(c) for c in rate_cells]
            col_values = [v for v in col_values if v is not None]
            if len(col_values) >= len(INDUSIND_BULK_CATEGORIES):
                for idx, cat in enumerate(INDUSIND_BULK_CATEGORIES):
                    rates.append({
                        "category": cat,
                        "tenure_label": "365 Days to < 1 Year 3 Months",
                        "tenure_min_days": 365,
                        "tenure_max_days": 455,
                        "general_rate": col_values[idx],
                    })
                break

    return rates


def scrape_indusind_long_term() -> List[Dict[str, Any]]:
    """
    Scrape IndusInd Bank FD interest rates across all original deposit slabs,
    keeping ONLY the long-term (1 Year & Above) Callable rate.
    """
    logger.info("Scraping IndusInd Bank long-term FD rates...")
    headers = {
        "User-Agent": USER_AGENT,
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }
    ts = int(time.time())
    rates: List[Dict[str, Any]] = []

    # 1. Under 3 Cr from HTML Table 0 on fixed-deposit-interest-rate.html
    try:
        r1 = requests.get(f"{INDUSIND_RETAIL_URL}?_t={ts}", headers=headers, timeout=20)
        r1.raise_for_status()
        s1 = BeautifulSoup(r1.text, "html.parser")
        tables = s1.find_all("table")
        if tables:
            for tr in tables[0].find_all("tr"):
                cols = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
                if len(cols) >= 2 and (cols[0].lower().startswith("1 year") or cols[0].lower().startswith("1 yr")):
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
    except Exception as e:
        logger.error("Error scraping IndusInd 'Under 3 Cr': %s", e)

    # 2. Discover & parse Bulk Withdrawable PDF from rates.html
    pdf_url = INDUSIND_DEFAULT_BULK_PDF
    try:
        r_page = requests.get(f"{INDUSIND_RATES_URL}?_t={ts}", headers=headers, timeout=20)
        if r_page.status_code == 200:
            sp = BeautifulSoup(r_page.text, "html.parser")
            for a in sp.find_all("a", href=True):
                href = a["href"]
                if "withdrawable-fixed-deposit-rate-applicable-to-retail-clients" in href.lower() and ".pdf" in href.lower():
                    pdf_url = urljoin(INDUSIND_RATES_URL, href)
                    break
    except Exception:
        pass

    try:
        logger.info("Downloading IndusInd bulk PDF from %s", pdf_url)
        pdf_resp = requests.get(f"{pdf_url}?_t={ts}", headers=headers, timeout=25)
        pdf_resp.raise_for_status()
        rates.extend(_parse_indusind_bulk_pdf(pdf_resp.content))
    except Exception as e:
        logger.error("Error scraping IndusInd bulk PDF: %s", e)

    logger.info("Scraped %d long-term rates for IndusInd Bank", len(rates))
    return rates


def save_indusind_rates(rates: List[Dict[str, Any]]):
    """Save IndusInd Bank rates to SQLite database."""
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM banks WHERE short_name = 'INDUSIND'")
    bank_row = cursor.fetchone()
    if not bank_row:
        logger.error("INDUSIND bank record not found in database!")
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
    logger.info("Saved %d IndusInd Bank FD rates into database.", len(rates))


if __name__ == "__main__":
    init_indusind_bank()
    rates = scrape_indusind_long_term()
    save_indusind_rates(rates)
    print(f"Done! Scraped and stored {len(rates)} IndusInd Bank long-term rates.")
