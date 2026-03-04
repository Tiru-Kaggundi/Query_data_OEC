"""OEC International Trade Analysis — Streamlit application."""

from __future__ import annotations

import os
from datetime import datetime

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from config import (
    ANNUAL_CUBES,
    DEFAULT_CUBE_KEY,
    DEFAULT_NUM_MONTHS,
    DEFAULT_NUM_YEARS,
    DEFAULT_PRODUCT_LEVEL,
    DEFAULT_TOP_SOURCES,
    PRODUCT_LEVELS,
)
from oec_client import OECClient, OECError
from analysis import build_annual_summary, build_alternative_sources, build_monthly_trend
from excel_export import create_excel_report
from pdf_export import create_pdf_report

load_dotenv()

# ──────────────────────────────────────────────────────────────────────
# Page config
# ──────────────────────────────────────────────────────────────────────
st.set_page_config(page_title="OEC Trade Analysis", page_icon="🌍", layout="wide")
st.title("OEC International Trade Analysis")
st.caption(
    "Analyze bilateral import flows, unit costs, and alternative sourcing "
    "using data from OEC.world"
)


# ──────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────

def _detect_cols(df: pd.DataFrame, level: str) -> tuple[str, str]:
    """Heuristic to find the ID column and human-readable name column."""
    cols = list(df.columns)
    id_col = f"{level} ID"
    name_col = level
    if id_col in cols and name_col in cols:
        return id_col, name_col
    id_candidates = [c for c in cols if c.upper().endswith(" ID") or c.lower() in ("id", "key")]
    name_candidates = [c for c in cols if c not in id_candidates]
    return (
        id_candidates[0] if id_candidates else cols[0],
        name_candidates[0] if name_candidates else (cols[1] if len(cols) > 1 else cols[0]),
    )


# ──────────────────────────────────────────────────────────────────────
# API token
# ──────────────────────────────────────────────────────────────────────
token = os.getenv("OEC_API_TOKEN", "")
with st.sidebar:
    if not token:
        token = st.text_input(
            "OEC API Token",
            type="password",
            help="Paste your OEC Pro API token here, or set OEC_API_TOKEN in a .env file.",
        )
if not token:
    st.info("Enter your **OEC API token** in the sidebar (or set `OEC_API_TOKEN` in `.env`).")
    st.stop()

client = OECClient(token)

# ──────────────────────────────────────────────────────────────────────
# Sidebar — query parameters
# ──────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.header("Query Parameters")

    cube_label = st.selectbox(
        "HS Revision / Data Cube",
        list(ANNUAL_CUBES.keys()),
        index=list(ANNUAL_CUBES.keys()).index(DEFAULT_CUBE_KEY),
    )
    cube = ANNUAL_CUBES[cube_label]

    hs_level = st.selectbox(
        "Product Depth",
        PRODUCT_LEVELS,
        index=PRODUCT_LEVELS.index(DEFAULT_PRODUCT_LEVEL),
    )


# ── Load reference data (cached) ─────────────────────────────────────

@st.cache_data(ttl=3600, show_spinner="Loading countries…")
def _load_members(token: str, cube: str, level: str) -> pd.DataFrame:
    return OECClient(token).get_members(cube, level)


try:
    imp_df = _load_members(token, cube, "Importer Country")
    exp_df = _load_members(token, cube, "Exporter Country")
    prod_df = _load_members(token, cube, hs_level)
except Exception as exc:
    st.error(f"Failed to load reference data from OEC: {exc}")
    st.stop()

if imp_df.empty or prod_df.empty:
    st.error(
        "The OEC API returned no country or product members for this cube. "
        "Double-check your token and the selected HS revision."
    )
    st.stop()

# ── Build searchable option lists ────────────────────────────────────

imp_id_col, imp_name_col = _detect_cols(imp_df, "Importer Country")
exp_id_col, exp_name_col = _detect_cols(exp_df, "Exporter Country")
prod_id_col, prod_name_col = _detect_cols(prod_df, hs_level)

imp_df["_opt"] = imp_df[imp_name_col].astype(str) + "  (" + imp_df[imp_id_col].astype(str) + ")"
exp_df["_opt"] = exp_df[exp_name_col].astype(str) + "  (" + exp_df[exp_id_col].astype(str) + ")"
prod_df["_opt"] = prod_df[prod_name_col].astype(str) + "  (" + prod_df[prod_id_col].astype(str) + ")"

imp_options = sorted(imp_df["_opt"].tolist())
exp_options = sorted(exp_df["_opt"].tolist())
prod_options = sorted(prod_df["_opt"].tolist())

imp_id_map: dict[str, str] = dict(zip(imp_df["_opt"], imp_df[imp_id_col]))
exp_id_map: dict[str, str] = dict(zip(exp_df["_opt"], exp_df[exp_id_col]))
prod_id_map: dict[str, str] = dict(zip(prod_df["_opt"], prod_df[prod_id_col]))

with st.sidebar:
    importer_choice = st.selectbox(
        "Importing Country", imp_options, index=None, placeholder="Search for a country…"
    )
    product_choice = st.selectbox(
        "Product", prod_options, index=None, placeholder="Search for a product…"
    )
    exporter_choice = st.selectbox(
        "Exporting Country (optional)", ["All countries"] + exp_options, index=0
    )
    st.divider()
    num_years = st.slider("Years of annual data", 1, 10, DEFAULT_NUM_YEARS)
    top_sources = st.slider("Top alternative sources", 5, 30, DEFAULT_TOP_SOURCES)
    st.divider()
    run = st.button("Run Analysis", type="primary", use_container_width=True)


# ──────────────────────────────────────────────────────────────────────
# Run analysis and store results in session_state
# ──────────────────────────────────────────────────────────────────────

if run:
    if not importer_choice or not product_choice:
        st.warning("Please select both an importing country and a product.")
        st.stop()

    importer_id = str(imp_id_map[importer_choice])
    product_id = prod_id_map[product_choice]
    exporter_id: str | None = (
        str(exp_id_map[exporter_choice]) if exporter_choice != "All countries" else None
    )
    importer_name = importer_choice.rsplit("  (", 1)[0]
    product_name = product_choice.rsplit("  (", 1)[0]
    exporter_name = exporter_choice.rsplit("  (", 1)[0] if exporter_id else "All countries"

    # ── Fetch annual data ────────────────────────────────────────────
    with st.spinner("Fetching annual trade data from OEC…"):
        try:
            all_exporters_df, annotations = client.fetch_annual_imports(
                cube=cube,
                importer_id=importer_id,
                hs_level=hs_level,
                product_id=product_id,
                exporter_id=None,
                num_years=num_years,
            )
        except OECError as exc:
            st.error(str(exc))
            st.stop()
        except Exception as exc:
            st.error(f"Unexpected error: {exc}")
            st.stop()

    if all_exporters_df.empty:
        st.warning(
            "No trade data found for the selected parameters. "
            "Try a different product, country, or HS revision."
        )
        st.stop()

    annual_summary = build_annual_summary(all_exporters_df, exporter_id=exporter_id)
    alt_sources = build_alternative_sources(all_exporters_df, top_n=top_sources)

    # ── Fetch monthly data ───────────────────────────────────────────
    monthly_trend = pd.DataFrame()
    monthly_available = False
    monthly_source_note = ""

    with st.spinner("Fetching monthly data…"):
        try:
            monthly_df, monthly_source_note = client.fetch_best_monthly(
                importer_id=importer_id,
                hs_level=hs_level,
                product_id=product_id,
                exporter_id=exporter_id,
                num_months=DEFAULT_NUM_MONTHS,
            )
            if not monthly_df.empty:
                monthly_available = True
        except Exception:
            pass

    # Freshness check: skip monthly data if it's older than latest annual year
    if monthly_available and not annual_summary.empty:
        latest_annual_year = int(annual_summary["Year"].max())
        raw_months = monthly_df["Month"] if "Month" in monthly_df.columns else pd.Series(dtype=int)
        if not raw_months.empty:
            latest_monthly_year = int(raw_months.max()) // 100
            if latest_monthly_year < latest_annual_year:
                monthly_available = False
                monthly_source_note = (
                    f"Monthly data only available up to {latest_monthly_year}, "
                    f"which is older than the latest annual data ({latest_annual_year}). "
                    "Omitted as not current enough."
                )

    if monthly_available:
        monthly_trend = build_monthly_trend(monthly_df, time_col="Month", exporter_id=exporter_id)
    else:
        monthly_trend = pd.DataFrame()

    # ── Prepare exports ──────────────────────────────────────────────
    years_str = (
        ", ".join(str(int(y)) for y in sorted(annual_summary["Year"].unique()))
        if not annual_summary.empty
        else ""
    )
    query_params = {
        "importer_name": importer_name,
        "product_name": product_name,
        "exporter_name": exporter_name,
        "hs_level": hs_level,
        "cube": cube_label,
        "years_covered": years_str,
    }

    monthly_for_export = monthly_trend if monthly_available else None
    excel_buf = create_excel_report(query_params, annual_summary, alt_sources, monthly_for_export)
    pdf_buf = create_pdf_report(query_params, annual_summary, alt_sources, monthly_for_export)

    safe = lambda s: s.replace("/", "-").replace(" ", "_")[:25]
    base_name = f"trade_{safe(importer_name)}_{safe(product_name)}_{datetime.now():%Y%m%d_%H%M}"

    # ── Store everything in session_state ─────────────────────────────
    st.session_state["results"] = {
        "annual_summary": annual_summary,
        "alt_sources": alt_sources,
        "monthly_trend": monthly_trend,
        "monthly_available": monthly_available,
        "monthly_source_note": monthly_source_note,
        "query_params": query_params,
        "excel_buf": excel_buf.getvalue(),
        "pdf_buf": pdf_buf.getvalue(),
        "base_name": base_name,
        "importer_name": importer_name,
        "product_name": product_name,
        "exporter_name": exporter_name,
        "cube_label": cube_label,
        "top_sources": top_sources,
    }


# ──────────────────────────────────────────────────────────────────────
# Display results from session_state
# ──────────────────────────────────────────────────────────────────────

if "results" not in st.session_state:
    st.info("Configure your query in the sidebar and click **Run Analysis**.")
    st.stop()

R = st.session_state["results"]
annual_summary = R["annual_summary"]
alt_sources = R["alt_sources"]
monthly_trend = R["monthly_trend"]
monthly_available = R["monthly_available"]
monthly_source_note = R["monthly_source_note"]

st.header(f"Trade Analysis: {R['product_name']}")
st.markdown(
    f"**Importer:** {R['importer_name']} &nbsp;|&nbsp; "
    f"**Exporter:** {R['exporter_name']} &nbsp;|&nbsp; "
    f"**Cube:** {R['cube_label']}"
)

# ── Headline metrics ─────────────────────────────────────────────────
if not annual_summary.empty:
    latest = annual_summary.iloc[-1]
    c1, c2, c3 = st.columns(3)
    c1.metric("Latest-Year Trade Value", f"${latest['Trade Value (USD)']:,.0f}")
    qty = latest.get("Quantity")
    c2.metric("Latest-Year Quantity", f"{qty:,.0f}" if pd.notna(qty) else "N/A")
    up = latest.get("Unit Price (USD)")
    c3.metric("Avg. Unit Price", f"${up:,.2f}" if pd.notna(up) else "N/A")

# ── Tabs ──────────────────────────────────────────────────────────────
tab_annual, tab_alt, tab_monthly = st.tabs(
    ["Annual Data", "Alternative Sources", "Monthly Trend"]
)

with tab_annual:
    if annual_summary.empty:
        st.info("No annual data available.")
    else:
        st.subheader("Annual Import Summary")
        display_fmt: dict[str, str] = {
            "Trade Value (USD)": "${:,.0f}",
            "Quantity": "{:,.0f}",
            "Unit Price (USD)": "${:,.2f}",
        }
        st.dataframe(
            annual_summary.style.format(display_fmt, na_rep="N/A"),
            use_container_width=True,
            hide_index=True,
        )
        if len(annual_summary) > 1:
            st.bar_chart(annual_summary.set_index("Year")["Trade Value (USD)"])

with tab_alt:
    if alt_sources.empty:
        st.info("No alternative-source data available.")
    else:
        st.subheader(f"Top {R['top_sources']} Exporting Countries (Latest Year)")
        alt_fmt: dict[str, str] = {
            "Trade Value (USD)": "${:,.0f}",
            "Share (%)": "{:.2f}%",
            "Unit Price (USD)": "${:,.2f}",
        }
        if "Quantity" in alt_sources.columns:
            alt_fmt["Quantity"] = "{:,.0f}"
        st.dataframe(
            alt_sources.style.format(alt_fmt, na_rep="N/A"),
            use_container_width=True,
        )
        chart_df = alt_sources.set_index("Exporter Country")[["Trade Value (USD)"]].head(10)
        st.bar_chart(chart_df)

with tab_monthly:
    if monthly_available and not monthly_trend.empty:
        st.subheader("Monthly Trade Trend")
        if monthly_source_note:
            st.caption(monthly_source_note)
        if "Month" in monthly_trend.columns and len(monthly_trend) > 0:
            st.caption(
                f"Period: **{monthly_trend['Month'].iloc[0]}** to "
                f"**{monthly_trend['Month'].iloc[-1]}**"
            )
        monthly_fmt: dict[str, str] = {"Trade Value (USD)": "${:,.0f}"}
        if "Quantity" in monthly_trend.columns:
            monthly_fmt["Quantity"] = "{:,.0f}"
        if "Unit Price (USD)" in monthly_trend.columns:
            monthly_fmt["Unit Price (USD)"] = "${:,.2f}"
        st.dataframe(
            monthly_trend.style.format(monthly_fmt, na_rep="N/A"),
            use_container_width=True, hide_index=True,
        )
        val_col = "Trade Value (USD)" if "Trade Value (USD)" in monthly_trend.columns else None
        if val_col and len(monthly_trend) > 1:
            idx = [c for c in monthly_trend.columns if c not in (val_col, "Quantity", "Unit Price (USD)")]
            if idx:
                st.line_chart(monthly_trend.set_index(idx[0])[val_col])
    else:
        msg = monthly_source_note if monthly_source_note else (
            "No monthly data could be found for this country/product combination. "
            "Monthly data coverage varies by country — it is most complete for the "
            "24 countries that report national customs data directly."
        )
        st.info(msg)


# ──────────────────────────────────────────────────────────────────────
# Downloads — Excel & PDF
# ──────────────────────────────────────────────────────────────────────
st.divider()
dl_col1, dl_col2 = st.columns(2)
with dl_col1:
    st.download_button(
        label="Download Excel Report",
        data=R["excel_buf"],
        file_name=f"{R['base_name']}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )
with dl_col2:
    st.download_button(
        label="Download PDF Report",
        data=R["pdf_buf"],
        file_name=f"{R['base_name']}.pdf",
        mime="application/pdf",
        use_container_width=True,
    )
