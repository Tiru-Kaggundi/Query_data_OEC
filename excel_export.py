"""Generate a multi-sheet Excel report from trade analysis DataFrames."""

from __future__ import annotations

import io
from datetime import datetime

import pandas as pd


def create_excel_report(
    query_params: dict,
    annual_df: pd.DataFrame,
    alt_sources_df: pd.DataFrame,
    monthly_df: pd.DataFrame | None = None,
) -> io.BytesIO:
    """
    Build an ``.xlsx`` workbook in memory and return it as a ``BytesIO`` buffer.

    Sheets
    ------
    - **Summary** — query metadata and headline numbers.
    - **Annual Data** — yearly import values with a bar chart.
    - **Alternative Sources** — ranked exporter list with a bar chart.
    - **Monthly Data** — (only if *monthly_df* is provided and non-empty).
    """
    buf = io.BytesIO()

    with pd.ExcelWriter(buf, engine="xlsxwriter") as writer:
        wb = writer.book

        # ---- Reusable formats ----
        title_fmt = wb.add_format({"bold": True, "font_size": 14})
        header_fmt = wb.add_format(
            {
                "bold": True,
                "bg_color": "#4472C4",
                "font_color": "#FFFFFF",
                "border": 1,
                "text_wrap": True,
            }
        )

        # ================================================================
        # Sheet: Summary
        # ================================================================
        summary_rows = [
            ("Report Generated", datetime.now().strftime("%Y-%m-%d %H:%M")),
            ("Importing Country", query_params.get("importer_name", "")),
            ("Product", query_params.get("product_name", "")),
            ("Exporting Country", query_params.get("exporter_name", "All countries")),
            ("HS Classification Level", query_params.get("hs_level", "")),
            ("Data Cube", query_params.get("cube", "")),
            ("Years Covered", query_params.get("years_covered", "")),
        ]
        summary = pd.DataFrame(summary_rows, columns=["Parameter", "Value"])
        summary.to_excel(writer, sheet_name="Summary", index=False, startrow=2)
        ws = writer.sheets["Summary"]
        ws.write(0, 0, "Trade Analysis Report", title_fmt)
        for i, col in enumerate(summary.columns):
            ws.write(2, i, col, header_fmt)
        ws.set_column("A:A", 28)
        ws.set_column("B:B", 55)

        # ================================================================
        # Sheet: Annual Data
        # ================================================================
        if not annual_df.empty:
            annual_df.to_excel(writer, sheet_name="Annual Data", index=False, startrow=1)
            ws = writer.sheets["Annual Data"]
            ws.write(0, 0, "Annual Import Data", title_fmt)
            for i, col in enumerate(annual_df.columns):
                ws.write(1, i, col, header_fmt)
            ws.set_column("A:A", 10)
            ws.set_column("B:B", 22)
            ws.set_column("C:C", 18)
            ws.set_column("D:D", 20)

            n_rows = len(annual_df)
            if n_rows > 1:
                chart = wb.add_chart({"type": "column"})
                chart.add_series(
                    {
                        "name": "Trade Value (USD)",
                        "categories": ["Annual Data", 2, 0, 1 + n_rows, 0],
                        "values": ["Annual Data", 2, 1, 1 + n_rows, 1],
                    }
                )
                chart.set_title({"name": "Annual Trade Value"})
                chart.set_y_axis({"name": "USD", "num_format": "$#,##0"})
                chart.set_x_axis({"name": "Year"})
                chart.set_legend({"none": True})
                ws.insert_chart("F2", chart, {"x_scale": 1.5, "y_scale": 1.2})

        # ================================================================
        # Sheet: Alternative Sources
        # ================================================================
        if not alt_sources_df.empty:
            alt_sources_df.to_excel(writer, sheet_name="Alternative Sources", startrow=1)
            ws = writer.sheets["Alternative Sources"]
            ws.write(0, 0, "Alternative Source Countries (Latest Year)", title_fmt)
            ws.write(1, 0, "Rank", header_fmt)
            for i, col in enumerate(alt_sources_df.columns):
                ws.write(1, i + 1, col, header_fmt)
            ws.set_column("A:A", 8)
            ws.set_column("B:B", 28)
            ws.set_column("C:C", 22)
            ws.set_column("D:D", 18)
            ws.set_column("E:E", 12)
            ws.set_column("F:F", 20)

            n = len(alt_sources_df)
            if n > 0:
                chart = wb.add_chart({"type": "bar"})
                chart.add_series(
                    {
                        "name": "Trade Value (USD)",
                        "categories": ["Alternative Sources", 2, 1, 1 + n, 1],
                        "values": ["Alternative Sources", 2, 2, 1 + n, 2],
                    }
                )
                chart.set_title({"name": "Top Exporters by Trade Value"})
                chart.set_x_axis({"name": "USD", "num_format": "$#,##0"})
                chart.set_legend({"none": True})
                ws.insert_chart("H2", chart, {"x_scale": 1.5, "y_scale": 1.5})

        # ================================================================
        # Sheet: Monthly Data (optional)
        # ================================================================
        if monthly_df is not None and not monthly_df.empty:
            monthly_df.to_excel(writer, sheet_name="Monthly Data", index=False, startrow=1)
            ws = writer.sheets["Monthly Data"]
            ws.write(0, 0, "Monthly Trade Data", title_fmt)
            for i, col in enumerate(monthly_df.columns):
                ws.write(1, i, col, header_fmt)
            for i in range(len(monthly_df.columns)):
                ws.set_column(i, i, 20)

    buf.seek(0)
    return buf
