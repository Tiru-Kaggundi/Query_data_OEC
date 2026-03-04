"""Generate a formatted PDF report from trade analysis DataFrames."""

from __future__ import annotations

import io
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import pandas as pd
from fpdf import FPDF


# ──────────────────────────────────────────────────────────────────────
# Chart helpers (render to in-memory PNG bytes)
# ──────────────────────────────────────────────────────────────────────

def _fmt_usd(x: float) -> str:
    if abs(x) >= 1e9:
        return f"${x / 1e9:.1f}B"
    if abs(x) >= 1e6:
        return f"${x / 1e6:.1f}M"
    if abs(x) >= 1e3:
        return f"${x / 1e3:.0f}K"
    return f"${x:,.0f}"


def _chart_to_bytes(fig: plt.Figure) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


def _annual_bar_chart(df: pd.DataFrame) -> bytes:
    fig, ax = plt.subplots(figsize=(5.5, 3))
    years = df["Year"].astype(int).astype(str)
    values = df["Trade Value (USD)"]
    bars = ax.bar(years, values, color="#4472C4", width=0.5)
    ax.set_title("Annual Trade Value", fontsize=11, fontweight="bold")
    ax.set_ylabel("USD")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: _fmt_usd(x)))
    for bar, val in zip(bars, values):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height(),
            _fmt_usd(val),
            ha="center", va="bottom", fontsize=8,
        )
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    return _chart_to_bytes(fig)


def _alt_sources_bar_chart(df: pd.DataFrame, top_n: int = 10) -> bytes:
    subset = df.head(top_n).iloc[::-1]  # reverse so top is at the top
    fig, ax = plt.subplots(figsize=(5.5, max(2.5, 0.35 * len(subset))))
    countries = subset["Exporter Country"]
    values = subset["Trade Value (USD)"]
    bars = ax.barh(countries, values, color="#4472C4", height=0.55)
    ax.set_title("Top Exporters by Trade Value", fontsize=11, fontweight="bold")
    ax.set_xlabel("USD")
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: _fmt_usd(x)))
    for bar, val in zip(bars, values):
        ax.text(
            bar.get_width(), bar.get_y() + bar.get_height() / 2,
            f" {_fmt_usd(val)}", ha="left", va="center", fontsize=7,
        )
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    return _chart_to_bytes(fig)


def _monthly_line_chart(df: pd.DataFrame) -> bytes:
    fig, ax = plt.subplots(figsize=(5.5, 3))
    months = df.iloc[:, 0].astype(str)
    values = df["Trade Value (USD)"]
    ax.plot(months, values, marker="o", color="#4472C4", linewidth=2, markersize=5)
    ax.fill_between(range(len(months)), values, alpha=0.1, color="#4472C4")
    ax.set_xticks(range(len(months)))
    ax.set_xticklabels(months, rotation=45, ha="right", fontsize=8)
    ax.set_title("Monthly Trade Value Trend", fontsize=11, fontweight="bold")
    ax.set_ylabel("USD")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: _fmt_usd(x)))
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    return _chart_to_bytes(fig)


# ──────────────────────────────────────────────────────────────────────
# PDF builder
# ──────────────────────────────────────────────────────────────────────

class _TradePDF(FPDF):
    """Thin FPDF subclass with header/footer branding."""

    _title_text: str = "Trade Analysis Report"

    def header(self):
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(120, 120, 120)
        self.cell(0, 6, self._title_text, align="L")
        self.cell(0, 6, datetime.now().strftime("%Y-%m-%d"), align="R", new_x="LMARGIN", new_y="NEXT")
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(4)

    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(150, 150, 150)
        self.cell(0, 8, f"Page {self.page_no()}/{{nb}}", align="C")

    # ── convenience methods ──

    def section_title(self, text: str):
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(30, 60, 120)
        self.ln(3)
        self.cell(0, 9, text, new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(68, 114, 196)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(4)

    def key_value(self, label: str, value: str):
        self.set_font("Helvetica", "B", 10)
        self.set_text_color(60, 60, 60)
        self.cell(55, 7, label + ":", align="L")
        self.set_font("Helvetica", "", 10)
        self.set_text_color(30, 30, 30)
        self.cell(0, 7, value, new_x="LMARGIN", new_y="NEXT")

    def add_table(self, df: pd.DataFrame, col_widths: list[float] | None = None):
        """Render a DataFrame as a styled table."""
        cols = list(df.columns)
        n = len(cols)
        usable = self.w - self.l_margin - self.r_margin
        if col_widths is None:
            col_widths = [usable / n] * n

        # Header row
        self.set_font("Helvetica", "B", 8)
        self.set_fill_color(68, 114, 196)
        self.set_text_color(255, 255, 255)
        for i, col in enumerate(cols):
            self.cell(col_widths[i], 7, str(col), border=1, fill=True, align="C")
        self.ln()

        # Data rows
        self.set_font("Helvetica", "", 8)
        self.set_text_color(30, 30, 30)
        fill = False
        for _, row in df.iterrows():
            if self.get_y() + 7 > self.h - 20:
                self.add_page()
                # Re-draw header row on new page
                self.set_font("Helvetica", "B", 8)
                self.set_fill_color(68, 114, 196)
                self.set_text_color(255, 255, 255)
                for i, col in enumerate(cols):
                    self.cell(col_widths[i], 7, str(col), border=1, fill=True, align="C")
                self.ln()
                self.set_font("Helvetica", "", 8)
                self.set_text_color(30, 30, 30)
                fill = False

            if fill:
                self.set_fill_color(230, 237, 248)
            else:
                self.set_fill_color(255, 255, 255)

            for i, col in enumerate(cols):
                val = row[col]
                text = _format_cell(col, val)
                align = "L" if i == 0 else "R"
                self.cell(col_widths[i], 7, text, border=1, fill=True, align=align)
            self.ln()
            fill = not fill

    def add_chart_image(self, png_bytes: bytes, w: float = 160):
        """Embed a matplotlib chart from in-memory PNG bytes."""
        if self.get_y() + 80 > self.h - 20:
            self.add_page()
        with io.BytesIO(png_bytes) as img_buf:
            self.image(img_buf, x=self.l_margin, w=w)
        self.ln(4)


def _format_cell(col_name: str, val) -> str:
    """Format a cell value based on column name heuristics."""
    if pd.isna(val):
        return "N/A"
    if "Trade Value" in col_name or "Unit Price" in col_name:
        return f"${val:,.0f}" if abs(val) >= 1 else f"${val:,.2f}"
    if "Quantity" in col_name:
        return f"{val:,.0f}"
    if "Share" in col_name:
        return f"{val:.2f}%"
    if "Year" in col_name:
        return str(int(val))
    return str(val)


# ──────────────────────────────────────────────────────────────────────
# Public API
# ──────────────────────────────────────────────────────────────────────

def create_pdf_report(
    query_params: dict,
    annual_df: pd.DataFrame,
    alt_sources_df: pd.DataFrame,
    monthly_df: pd.DataFrame | None = None,
) -> io.BytesIO:
    """
    Build a multi-section PDF report and return it as a ``BytesIO`` buffer.

    Sections mirror the Excel workbook sheets:
    1. Summary — query metadata and headline numbers.
    2. Annual Data — table + column chart.
    3. Alternative Sources — table + horizontal bar chart.
    4. Monthly Data — table + line chart (if provided).
    """
    pdf = _TradePDF(orientation="P", unit="mm", format="A4")
    pdf._title_text = (
        f"Trade Analysis: {query_params.get('product_name', '')} - "
        f"{query_params.get('importer_name', '')}"
    )
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    # ── 1. Report title ──────────────────────────────────────────────
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(30, 60, 120)
    pdf.cell(0, 12, "Trade Analysis Report", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    # ── 2. Summary section ───────────────────────────────────────────
    pdf.section_title("Query Summary")
    pdf.key_value("Report Generated", datetime.now().strftime("%Y-%m-%d %H:%M"))
    pdf.key_value("Importing Country", query_params.get("importer_name", ""))
    pdf.key_value("Product", query_params.get("product_name", ""))
    pdf.key_value("Exporting Country", query_params.get("exporter_name", "All countries"))
    pdf.key_value("HS Classification", query_params.get("hs_level", ""))
    pdf.key_value("Data Cube", query_params.get("cube", ""))
    pdf.key_value("Years Covered", query_params.get("years_covered", ""))

    # Headline metrics
    if not annual_df.empty:
        latest = annual_df.iloc[-1]
        pdf.ln(4)
        pdf.set_font("Helvetica", "B", 10)
        pdf.set_text_color(30, 60, 120)
        pdf.cell(0, 7, "Key Figures (Latest Year)", new_x="LMARGIN", new_y="NEXT")
        tv = latest["Trade Value (USD)"]
        qty = latest.get("Quantity")
        up = latest.get("Unit Price (USD)")
        pdf.key_value("Trade Value", f"${tv:,.0f}")
        pdf.key_value("Quantity", f"{qty:,.0f}" if pd.notna(qty) else "N/A")
        pdf.key_value("Avg. Unit Price", f"${up:,.2f}" if pd.notna(up) else "N/A")

    # ── 3. Annual Data ───────────────────────────────────────────────
    if not annual_df.empty:
        pdf.section_title("Annual Import Data")
        usable = pdf.w - pdf.l_margin - pdf.r_margin
        pdf.add_table(annual_df, col_widths=[usable * 0.15, usable * 0.30, usable * 0.25, usable * 0.30])
        pdf.ln(3)
        if len(annual_df) > 1:
            pdf.add_chart_image(_annual_bar_chart(annual_df))

    # ── 4. Alternative Sources ───────────────────────────────────────
    if not alt_sources_df.empty:
        pdf.section_title("Alternative Source Countries (Latest Year)")
        n_cols = len(alt_sources_df.columns)
        usable = pdf.w - pdf.l_margin - pdf.r_margin

        has_qty = "Quantity" in alt_sources_df.columns
        if has_qty:
            widths = [usable * w for w in (0.03, 0.24, 0.22, 0.17, 0.12, 0.22)]
        else:
            widths = [usable * w for w in (0.04, 0.28, 0.26, 0.16, 0.26)]

        # Include the rank index as a column for the table
        display = alt_sources_df.reset_index().rename(columns={"index": "#"})
        if len(widths) != len(display.columns):
            widths = [usable / len(display.columns)] * len(display.columns)
        pdf.add_table(display, col_widths=widths)
        pdf.ln(3)
        pdf.add_chart_image(_alt_sources_bar_chart(alt_sources_df))

    # ── 5. Monthly Data ──────────────────────────────────────────────
    if monthly_df is not None and not monthly_df.empty:
        pdf.section_title("Monthly Trade Data")
        usable = pdf.w - pdf.l_margin - pdf.r_margin
        n_mc = len(monthly_df.columns)
        pdf.add_table(monthly_df, col_widths=[usable / n_mc] * n_mc)
        pdf.ln(3)
        if len(monthly_df) > 1 and "Trade Value (USD)" in monthly_df.columns:
            pdf.add_chart_image(_monthly_line_chart(monthly_df))
    else:
        pdf.section_title("Monthly Trade Data")
        pdf.set_font("Helvetica", "I", 10)
        pdf.set_text_color(100, 100, 100)
        pdf.multi_cell(
            0, 6,
            "Monthly bilateral trade data was not available for this query. "
            "The Comtrade monthly cube covers a limited set of reporter countries "
            "and time periods.",
        )

    # ── Finalize ─────────────────────────────────────────────────────
    buf = io.BytesIO()
    pdf.output(buf)
    buf.seek(0)
    return buf
