import re
import time
import zlib
import logging
from datetime import datetime, date
from typing import List, Dict, Any, Optional, Tuple
import requests

from backend.sbi_service import get_db_connection, parse_tenure_days

logger = logging.getLogger("yes_service")

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
YES_CHANNEL_TOKEN = "21f7ccfa2fc3401091938f541a6f8f2a"
YES_CONTENT_API = "https://www.yes.bank.in/sites/web/content/published/api/v1.1"
YES_RETAIL_PDF_NAME = "allratesandcharges_pdf.pdf"
YES_BULK_PDF_NAME = "bulk_fixed_deposit_interest_rates_v1_pdf.pdf"


def init_yes_bank():
    """Seed Yes Bank (private) into the banks table if not already present."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, bank_type FROM banks WHERE short_name = 'YES'")
    row = cursor.fetchone()
    if not row:
        cursor.execute("""
        INSERT INTO banks (name, short_name, logo_url, website_url, bank_type, is_active)
        VALUES (
            'Yes Bank',
            'YES',
            'https://upload.wikimedia.org/wikipedia/commons/4/4f/Yes_Bank_SVG_Logo.svg',
            'https://www.yes.bank.in',
            'private',
            1
        )
        """)
        conn.commit()
        logger.info("Seeded Yes Bank (private) into database.")
    elif row["bank_type"] != "private":
        cursor.execute("UPDATE banks SET bank_type = 'private' WHERE id = ?", (row["id"],))
        conn.commit()
    conn.close()


YES_FALLBACK_IDS = {
    YES_RETAIL_PDF_NAME: "CONT13C66A7E18434B48BC40248F6202F4A4",
    YES_BULK_PDF_NAME: "CONTA391B2F09BF64C72BF6C2CD073F98131",
}


def _fetch_yes_pdf(filename: str) -> bytes:
    """Resolve a Yes Bank PDF asset via Oracle Content Delivery API and download its bytes."""
    api_headers = {
        "User-Agent": USER_AGENT,
        "channelToken": YES_CHANNEL_TOKEN,
        "Authorization": "session",
    }
    meta_url = f'{YES_CONTENT_API}/items?q=(name eq "{filename}")'
    file_id = None
    for attempt in range(2):
        try:
            meta_resp = requests.get(meta_url, headers=api_headers, timeout=20)
            meta_resp.raise_for_status()
            items = meta_resp.json().get("items", [])
            if items:
                file_id = items[0]["id"]
                break
        except Exception as e:
            logger.warning("Yes Bank metadata fetch attempt %d failed for %s: %s", attempt + 1, filename, e)
            time.sleep(1.0)

    if not file_id:
        file_id = YES_FALLBACK_IDS.get(filename)
        if not file_id:
            raise RuntimeError(f"Yes Bank asset not found in Oracle Content API: {filename}")
        logger.info("Using fallback Oracle asset ID %s for %s", file_id, filename)

    pdf_url = (
        f"{YES_CONTENT_API}/assets/{file_id}/native/{filename}"
        f"?download=false&channelToken={YES_CHANNEL_TOKEN}"
    )
    pdf_resp = requests.get(pdf_url, headers={"User-Agent": USER_AGENT}, timeout=45)
    pdf_resp.raise_for_status()
    if not pdf_resp.content.startswith(b"%PDF"):
        raise RuntimeError(f"Downloaded content for {filename} is not a valid PDF")
    return pdf_resp.content


def _extract_pdf_text_streams(pdf_bytes: bytes) -> List[List[str]]:
    """Extract ordered text lines from each PDF content stream using Tj/TJ operators."""
    streams: List[List[str]] = []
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
        lines: List[str] = []
        for tok_m in re.finditer(r"(\[[^\]]*\]\s*TJ|\([^)]*\)\s*Tj)", txt):
            tok = tok_m.group(1)
            if tok.endswith("TJ"):
                parts = [p.group(1) for p in re.finditer(r"\(([^)]*)\)", tok)]
                line = "".join(parts)
            else:
                line = tok[1:tok.rfind(")")]
            line = line.replace("\\(", "(").replace("\\)", ")").strip()
            if line:
                lines.append(line)
        if lines:
            streams.append(lines)
    return streams


def _normalize_date_str(raw: str) -> str:
    """Convert dates like '20th Dec 2026' or '20th Nov, 2026' to YYYY-MM-DD when possible."""
    cleaned = re.sub(r"(\d+)(st|nd|rd|th)\b", r"\1", raw.replace(",", ""), flags=re.I).strip()
    for fmt in ("%d %b %Y", "%d %B %Y", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return date.today().isoformat()


def _parse_retail_long_term(pdf_bytes: bytes) -> Optional[Dict[str, Any]]:
    """Parse Domestic FD (< 3 Cr) 12 months General Public rate from allratesandcharges_pdf.pdf."""
    streams = _extract_pdf_text_streams(pdf_bytes)
    for lines in streams:
        joined = " ".join(lines).lower()
        if "less than inr 3 cr" not in joined and "applicable for deposits <" not in joined:
            continue

        eff_date = date.today().isoformat()
        eff_m = re.search(r"w\.e\.f\.?\s*([0-9]{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+,?\s+[0-9]{4})", " ".join(lines), re.I)
        if eff_m:
            eff_date = _normalize_date_str(eff_m.group(1))

        # Locate the Domestic FD section (before NRE / Recurring Deposit)
        for i, line in enumerate(lines):
            if line.lower().strip() == "12 months":
                # Collect the next few tokens to find the first percentage (Regular Interest Rate)
                pct_tokens: List[float] = []
                for j in range(i + 1, min(i + 12, len(lines))):
                    # PDF sometimes splits '6.' and '75' and '%' across tokens
                    window = "".join(lines[i + 1 : j + 1])
                    m_pct = re.findall(r"(\d+\.\d+)\s*%", window)
                    if m_pct:
                        rate_val = float(m_pct[0])
                        min_d, max_d = parse_tenure_days("12 months")
                        return {
                            "category": "Under 3 Cr",
                            "tenure_label": "12 Months",
                            "tenure_min_days": max(min_d, 365),
                            "tenure_max_days": max_d,
                            "general_rate": rate_val,
                            "effective_date": eff_date,
                        }
    return None


def _normalize_bulk_slab(raw_slab: str) -> str:
    """Clean spacing in Yes Bank bulk slab labels while preserving original brackets."""
    s = re.sub(r"\s+", " ", raw_slab).strip()
    s = re.sub(r"\bCR\b", "Cr", s, flags=re.I)
    s = re.sub(r"(\d)Cr\b", r"\1 Cr", s, flags=re.I)
    s = re.sub(r"\s*-\s*", " - ", s)
    s = re.sub(r"\s*<\s*", " <", s)
    # Turn "50 Cr <100 Cr" into "50 Cr - <100 Cr" for readability if no '-'
    s = re.sub(r"(Cr)\s+<(\d)", r"\1 - <\2", s)
    return re.sub(r"\s+", " ", s).strip()


def _parse_bulk_long_term(pdf_bytes: bytes) -> List[Dict[str, Any]]:
    """Parse Bulk FD (>= 3 Cr) Callable 12M (1 Year) General Public rates from bulk PDF."""
    streams = _extract_pdf_text_streams(pdf_bytes)
    for lines in streams:
        joined = " ".join(lines).lower()
        if "callable deposit" not in joined or "not allowed" in joined:
            continue

        eff_date = date.today().isoformat()
        for idx, line in enumerate(lines):
            if "applicable for date" in line.lower() and idx + 1 < len(lines):
                eff_date = _normalize_date_str(lines[idx + 1])
                break

        # Collect slab headers up to the first tenure row ("7 days to 14 days")
        try:
            first_tenure_idx = next(i for i, l in enumerate(lines) if "7 days to 14 days" in l.lower())
        except StopIteration:
            continue

        header_tokens = lines[:first_tenure_idx]
        slabs: List[str] = []
        buf = ""
        for tok in header_tokens:
            buf = f"{buf} {tok}".strip() if buf else tok
            # A slab header ends when it contains '<...Cr' or 'above'
            if re.search(r"<\s*\d+(?:\.\d+)?\s*Cr\b", buf, re.I) or "above" in buf.lower():
                slabs.append(_normalize_bulk_slab(buf))
                buf = ""
        if not slabs:
            continue

        # Find the "12M (1 Year)" row
        target_idx = None
        for idx, line in enumerate(lines):
            low = line.lower()
            if "12m" in low and "1 year" in low:
                target_idx = idx
                break
        if target_idx is None:
            continue

        # Collect the next len(slabs) percentage values (some may be split across tokens like '%' alone)
        pct_vals: List[float] = []
        j = target_idx + 1
        acc = ""
        while j < len(lines) and len(pct_vals) < len(slabs):
            tok = lines[j]
            # Stop if we hit the next tenure row
            if re.search(r"\d+\s*(?:M|D|YR|Year)", tok, re.I) and "%" not in tok and not re.match(r"^\d+(\.\d+)?$", tok):
                break
            acc += tok
            m = re.fullmatch(r"(\d+(?:\.\d+)?)%", acc)
            if m:
                pct_vals.append(float(m.group(1)))
                acc = ""
            j += 1

        if len(pct_vals) != len(slabs):
            logger.warning("Yes Bank bulk slab/rate count mismatch: %d slabs vs %d rates", len(slabs), len(pct_vals))
            continue

        results: List[Dict[str, Any]] = []
        for slab, rate_val in zip(slabs, pct_vals):
            results.append({
                "category": slab,
                "tenure_label": "12M (1 Year)",
                "tenure_min_days": 365,
                "tenure_max_days": 365,
                "general_rate": rate_val,
                "effective_date": eff_date,
            })
        return results
    return []


def scrape_yes_long_term() -> List[Dict[str, Any]]:
    """
    Scrape Yes Bank FD interest rates across all original deposit slabs,
    keeping ONLY the long-term (1 Year) General Public Callable rate.
    """
    logger.info("Scraping Yes Bank long-term FD rates from Oracle Content API...")
    rates: List[Dict[str, Any]] = []

    retail_pdf = _fetch_yes_pdf(YES_RETAIL_PDF_NAME)
    retail_entry = _parse_retail_long_term(retail_pdf)
    if retail_entry:
        rates.append(retail_entry)
    else:
        logger.warning("Could not extract Yes Bank Retail (< 3 Cr) 12 Months rate.")

    bulk_pdf = _fetch_yes_pdf(YES_BULK_PDF_NAME)
    bulk_entries = _parse_bulk_long_term(bulk_pdf)
    if bulk_entries and rates:
        # Align effective_date so /api/rates/latest (which groups by MAX(effective_date) per bank) returns both retail & bulk
        rates[0]["effective_date"] = bulk_entries[0]["effective_date"]
    rates.extend(bulk_entries)

    logger.info("Extracted %d Yes Bank long-term FD rates.", len(rates))
    return rates


def save_yes_rates(rates: List[Dict[str, Any]]):
    """Persist Yes Bank long-term FD rates to fd_rates.db."""
    init_yes_bank()
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM banks WHERE short_name = 'YES'")
    bank_id = cursor.fetchone()["id"]

    start_time = datetime.now()
    try:
        if not rates:
            raise ValueError("No Yes Bank FD rates extracted; aborting overwrite.")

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
        logger.info("Saved %d Yes Bank rates to database.", len(rates))
    except Exception as e:
        conn.rollback()
        duration = (datetime.now() - start_time).total_seconds()
        cursor.execute("""
        INSERT INTO scrape_logs (bank_id, status, error_message, duration_seconds)
        VALUES (?, 'FAILED', ?, ?)
        """, (bank_id, str(e), duration))
        conn.commit()
        logger.error("Failed to save Yes Bank rates: %s", e)
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    extracted = scrape_yes_long_term()
    for item in extracted:
        print(item)
    save_yes_rates(extracted)
