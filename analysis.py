"""Analysis utilities — turn raw OEC DataFrames into report-ready tables."""

from __future__ import annotations

import pandas as pd


def _safe_unit_price(value: float, quantity: float) -> float | None:
    """Return value / quantity, or ``None`` when division is impossible."""
    if pd.isna(quantity) or pd.isna(value) or quantity <= 0:
        return None
    return value / quantity


# ------------------------------------------------------------------
# Annual summary
# ------------------------------------------------------------------

def build_annual_summary(
    df: pd.DataFrame,
    exporter_id: str | None = None,
) -> pd.DataFrame:
    """
    Aggregate annual trade data into a year-level summary.

    If *exporter_id* is given the data is first filtered to that bilateral
    pair; otherwise values are summed across all exporters.
    """
    _empty = pd.DataFrame(columns=["Year", "Trade Value (USD)", "Quantity", "Unit Price (USD)"])
    if df.empty:
        return _empty

    work = df.copy()

    exp_id_col = "Exporter Country ID"
    if exporter_id and exp_id_col in work.columns:
        work = work[work[exp_id_col] == exporter_id]
    if work.empty:
        return _empty

    value_col = "Trade Value"
    qty_col = "Quantity"

    agg: dict[str, str] = {value_col: "sum"}
    if qty_col in work.columns:
        agg[qty_col] = "sum"

    grouped = work.groupby("Year", as_index=False).agg(agg)

    if qty_col not in grouped.columns:
        grouped[qty_col] = None

    grouped["Unit Price (USD)"] = grouped.apply(
        lambda r: _safe_unit_price(r[value_col], r[qty_col]), axis=1
    )
    grouped = grouped.sort_values("Year")
    grouped = grouped.rename(columns={value_col: "Trade Value (USD)", qty_col: "Quantity"})
    return grouped[["Year", "Trade Value (USD)", "Quantity", "Unit Price (USD)"]].reset_index(drop=True)


# ------------------------------------------------------------------
# Alternative sources
# ------------------------------------------------------------------

def build_alternative_sources(
    df: pd.DataFrame,
    top_n: int = 10,
    latest_year_only: bool = True,
) -> pd.DataFrame:
    """
    Rank exporter countries by import-trade-value for one importer + product.

    Returns a 1-indexed DataFrame sorted descending by trade value.
    """
    if df.empty:
        return pd.DataFrame()

    value_col = "Trade Value"
    qty_col = "Quantity"
    exp_col = "Exporter Country"
    exp_id_col = "Exporter Country ID"

    work = df.copy()

    if latest_year_only and "Year" in work.columns:
        latest = work["Year"].max()
        work = work[work["Year"] == latest]

    if work.empty:
        return pd.DataFrame()

    group_cols = [c for c in (exp_id_col, exp_col) if c in work.columns]
    if not group_cols:
        return pd.DataFrame()

    agg: dict[str, str] = {value_col: "sum"}
    has_qty = qty_col in work.columns
    if has_qty:
        agg[qty_col] = "sum"

    grouped = work.groupby(group_cols, as_index=False).agg(agg)

    total_value = grouped[value_col].sum()
    grouped["Share (%)"] = (
        (grouped[value_col] / total_value * 100).round(2) if total_value > 0 else 0.0
    )

    if has_qty:
        grouped["Unit Price (USD)"] = grouped.apply(
            lambda r: _safe_unit_price(r[value_col], r[qty_col]), axis=1
        )
    else:
        grouped["Unit Price (USD)"] = None

    grouped = grouped.sort_values(value_col, ascending=False).head(top_n)

    out_cols = [exp_col, value_col]
    if has_qty:
        out_cols.append(qty_col)
    out_cols += ["Share (%)", "Unit Price (USD)"]
    out_cols = [c for c in out_cols if c in grouped.columns]

    result = grouped[out_cols].copy()
    rename = {value_col: "Trade Value (USD)"}
    if qty_col in result.columns:
        rename[qty_col] = "Quantity"
    result = result.rename(columns=rename)
    result = result.reset_index(drop=True)
    result.index = result.index + 1  # 1-based rank
    return result


# ------------------------------------------------------------------
# Monthly trend
# ------------------------------------------------------------------

def _yyyymm_to_label(code: int | str) -> str:
    """Convert a YYYYMM integer (e.g. 202210) to 'Oct 22'."""
    s = str(int(code))
    if len(s) != 6:
        return s
    month_names = [
        "", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
    ]
    mm = int(s[4:6])
    yy = s[2:4]
    if 1 <= mm <= 12:
        return f"{month_names[mm]} {yy}"
    return s


def build_monthly_trend(
    df: pd.DataFrame,
    time_col: str = "Month",
    exporter_id: str | None = None,
) -> pd.DataFrame:
    """Aggregate sub-annual data into a time-series table."""
    if df.empty:
        return pd.DataFrame()

    value_col = "Trade Value"
    qty_col = "Quantity"
    exp_id_col = "Exporter Country ID"

    work = df.copy()

    if exporter_id and exp_id_col in work.columns:
        work = work[work[exp_id_col] == exporter_id]
    if work.empty or time_col not in work.columns:
        return pd.DataFrame()

    agg: dict[str, str] = {}
    if value_col in work.columns:
        agg[value_col] = "sum"
    if qty_col in work.columns:
        agg[qty_col] = "sum"
    if not agg:
        return pd.DataFrame()

    grouped = work.groupby(time_col, as_index=False).agg(agg)

    if qty_col in grouped.columns and value_col in grouped.columns:
        grouped["Unit Price (USD)"] = grouped.apply(
            lambda r: _safe_unit_price(r[value_col], r[qty_col]), axis=1
        )

    grouped = grouped.sort_values(time_col)

    # Convert YYYYMM codes to human-readable labels (e.g. "Oct 22")
    grouped[time_col] = grouped[time_col].apply(_yyyymm_to_label)

    rename = {}
    if value_col in grouped.columns:
        rename[value_col] = "Trade Value (USD)"
    if qty_col in grouped.columns:
        rename[qty_col] = "Quantity"
    grouped = grouped.rename(columns=rename)
    return grouped.reset_index(drop=True)
