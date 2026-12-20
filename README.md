# 🏦 YIL FD tracker

A single-page dashboard that scrapes official Indian bank portals and PDFs for their active Fixed Deposit (FD) interest rates, adhering to the Government of India / RBI daily disclosure mandate.

Tracks **General Public Callable** FD rates across **12 Indian banks** (**5 Public** + **7 Private**), preserving each bank's original deposit amount slabs.

---

## 🏛️ Supported Banks

### Public Sector Banks *(Short Period + Long Period 1 Year+)*
- **State Bank of India (`SBI`)** — `backend/sbi_service.py`
- **Bank of Baroda (`BOB`)** — `backend/bob_service.py`
- **Union Bank of India (`UBI`)** — `backend/ubi_service.py`
- **Punjab National Bank (`PNB`)** — `backend/pnb_service.py`
- **Indian Bank (`INDB`)** — `backend/ib_service.py`

### Private Sector Banks *(Long Period 1 Year+ only)*
- **HDFC Bank (`HDFC`)** — `backend/hdfc_service.py`
- **ICICI Bank (`ICICI`)** — `backend/icici_service.py`
- **Kotak Mahindra Bank (`KOTAK`)** — `backend/kotak_service.py`
- **IndusInd Bank (`INDUSIND`)** — `backend/indusind_service.py`
- **IDBI Bank (`IDBI`)** — `backend/idbi_service.py`
- **Yes Bank (`YES`)** — `backend/yes_service.py`
- **IDFC FIRST Bank (`IDFC`)** — `backend/idfc_service.py`

---

## 🚀 Features

- **Original Bank Classifications**: Preserves each bank's exact published deposit brackets (retail `< ₹3 Cr` through bulk tiers up to `₹2000 Cr+`) across HTML tables and PDF rate sheets.
- **Bank Sector & Bank Filters**: Toggle between **All**, **Public Banks**, and **Private Banks** (automatically switches to Long Period view for Private Banks), or filter by an individual bank.
- **Min / Max Deposit Range Filter**: Filter slabs dynamically across any deposit amount range (`₹0 Cr` to `No Limit`).
- **Tenure View Toggle**: Switch cleanly between **Short Period FD** and **Long Period FD (1 Year & Above)**.
- **Sorted Highest to Lowest**: Rates in every view are always sorted descending from highest to lowest interest rate, with `TOP` rate highlighting and distinct color-coded bank badges.
- **Live Sync & Persistence**: Multi-threaded Python HTTP server with SQLite storage (`fd_rates.db`), daily background scheduler, and an on-demand **"Scrape All Banks"** button.

---

## 📁 Project Structure

```text
FD-Scraper/
├── backend/
│   ├── sbi_service.py        # SBI scraper + shared DB & tenure helpers
│   ├── bob_service.py        # Bank of Baroda scraper
│   ├── ubi_service.py        # Union Bank of India scraper (HTML + PDF)
│   ├── pnb_service.py        # Punjab National Bank scraper
│   ├── ib_service.py         # Indian Bank scraper
│   ├── hdfc_service.py       # HDFC Bank scraper
│   ├── icici_service.py      # ICICI Bank scraper
│   ├── kotak_service.py      # Kotak Mahindra Bank scraper
│   ├── indusind_service.py   # IndusInd Bank scraper (HTML + PDF)
│   ├── idbi_service.py       # IDBI Bank scraper
│   ├── yes_service.py        # Yes Bank scraper (Oracle Content API + PDF)
│   ├── idfc_service.py       # IDFC FIRST Bank scraper (HTML + PDF)
│   ├── server.py             # HTTP server, REST API & background scheduler
│   └── requirements.txt      # Python dependencies
├── frontend/
│   └── index.html            # Single-page dashboard (Tailwind CSS)
├── fd_rates.db               # SQLite database (auto-created/updated locally)
├── run.py                    # Application entrypoint
└── README.md
```

---

## 🏃 Quick Start

Install dependencies and run the server locally:

```bash
pip install -r backend/requirements.txt
python run.py
```

Then open your browser at:
👉 **[http://localhost:8000](http://localhost:8000)**

---

## 🔌 API Endpoints

- `GET /api/rates/latest` — Latest active FD interest rates across all tracked banks.
- `GET /api/categories` — Distinct original deposit slab categories.
- `GET /api/banks` — List of tracked banking institutions (`public` and `private`).
- `GET /api/stats` — Summary metrics and last scrape timestamp.
- `POST /api/scrape/trigger` — Trigger an immediate live scrape across all 12 banks.
