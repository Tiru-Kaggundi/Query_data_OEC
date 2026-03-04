# OEC Trade Analysis Tool

A local Streamlit web app that queries the [OEC.world](https://oec.world) API to
analyse international trade flows and export the results to Excel.

## Features

- Query bilateral trade data for **any product** (HS2 / HS4 / HS6) and **any
  country pair**.
- View the **last N years** of annual imports with trade value, quantity, and
  implied unit price.
- **Alternative-source ranking** — discover the top exporting countries for a
  product, with market share and unit prices.
- **Monthly trend** (when available) — automatically detected from OEC monthly
  cubes.
- **One-click Excel download** per query with formatted sheets and charts.

## Quick start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Configure your API token
cp .env.example .env
# Edit .env and paste your OEC Pro token

# 3. Run the app
streamlit run app.py
```

The app will open in your browser. You can also enter the token directly in the
sidebar if you prefer not to use a `.env` file.

## Project structure

| File | Purpose |
|---|---|
| `app.py` | Streamlit UI — inputs, results display, Excel download |
| `oec_client.py` | Thin wrapper around the OEC Tesseract API |
| `analysis.py` | Transform raw API data into annual summaries, rankings |
| `excel_export.py` | Build multi-sheet `.xlsx` reports in memory |
| `config.py` | Default constants (cubes, levels, time ranges) |
| `.env` | **Your API token — git-ignored** |
| `.env.example` | Placeholder so others know what to configure |

## Data source

Trade data comes from the **BACI** database (CEPII) via the Observatory of
Economic Complexity. Annual bilateral trade is available from 1995 onward
depending on the HS revision chosen.

## Notes

- Monthly bilateral trade data is **not** part of the annual BACI cubes. The
  app will automatically use monthly cubes if OEC makes them available for your
  query.
- Unit prices shown are **average customs unit values** (trade value / quantity)
  and are not firm price quotes.
