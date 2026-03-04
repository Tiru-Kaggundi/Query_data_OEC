"""Thin client for the OEC Tesseract OLAP API."""

from __future__ import annotations

import requests
import pandas as pd


class OECError(Exception):
    """Raised for OEC-specific API problems."""


class OECClient:
    """Authenticated wrapper around the OEC v2 Tesseract API."""

    BASE_URL = "https://api-v2.oec.world/tesseract"

    def __init__(self, token: str):
        if not token or not token.strip():
            raise OECError("API token must not be empty.")
        self.token = token.strip()

    # ------------------------------------------------------------------
    # Low-level helpers
    # ------------------------------------------------------------------

    def _build_url(self, endpoint: str, params: dict | None = None) -> str:
        """Build a URL with OEC-style encoding (spaces → ``+``)."""
        all_params: dict[str, str] = dict(params) if params else {}
        all_params["token"] = self.token
        parts = [
            f"{str(k).replace(' ', '+')}={str(v).replace(' ', '+')}"
            for k, v in all_params.items()
        ]
        return f"{self.BASE_URL}/{endpoint}?" + "&".join(parts)

    def _request(self, endpoint: str, params: dict | None = None) -> dict:
        """GET *endpoint* with *params* and return parsed JSON."""
        url = self._build_url(endpoint, params)
        try:
            resp = requests.get(url, timeout=120)
        except requests.exceptions.Timeout:
            raise OECError("Request timed out — the OEC server may be slow.")
        except requests.exceptions.ConnectionError:
            raise OECError("Cannot reach the OEC API. Check your internet connection.")

        if resp.status_code == 401:
            raise OECError("Invalid API token. Check your OEC Pro subscription.")
        if resp.status_code == 404:
            raise OECError("Resource not found (404). The cube or dimension level may not exist.")
        if not resp.ok:
            raise OECError(f"HTTP {resp.status_code}: {resp.text[:500]}")

        try:
            return resp.json()
        except ValueError:
            raise OECError("OEC returned non-JSON content.")

    # ------------------------------------------------------------------
    # Reference / metadata helpers
    # ------------------------------------------------------------------

    def get_members(self, cube: str, level: str) -> pd.DataFrame:
        """Return all members (unique values) for *level* inside *cube*."""
        result = self._request("members", {"cube": cube, "level": level})
        data = result.get("data", result.get("members", []))
        return pd.DataFrame(data) if data else pd.DataFrame()

    def get_cubes(self) -> list:
        """Return the raw cubes list from /cubes."""
        result = self._request("cubes", {})
        return result.get("cubes", [])

    # ------------------------------------------------------------------
    # Generic trade-data query
    # ------------------------------------------------------------------

    def fetch_trade_data(
        self,
        cube: str,
        drilldowns: list[str],
        measures: list[str],
        include: dict[str, str | int | list] | None = None,
        time: str | None = None,
        sort: str | None = None,
        limit: int | None = None,
    ) -> tuple[pd.DataFrame, dict]:
        """
        Query ``data.jsonrecords`` and return *(DataFrame, annotations)*.

        *include* maps dimension-level names to value(s), e.g.
        ``{"Importer Country": "nacan", "HS4": 21001}``.
        """
        params: dict[str, str] = {
            "cube": cube,
            "drilldowns": ",".join(drilldowns),
            "measures": ",".join(measures),
        }
        if include:
            inc_parts: list[str] = []
            for lvl, vals in include.items():
                if isinstance(vals, (list, tuple)):
                    v = ",".join(str(x) for x in vals)
                else:
                    v = str(vals)
                inc_parts.append(f"{lvl}:{v}")
            params["include"] = ";".join(inc_parts)
        if time:
            params["time"] = time
        if sort:
            params["sort"] = sort
        if limit is not None:
            params["limit"] = f"{limit},0"

        result = self._request("data.jsonrecords", params)
        df = pd.DataFrame(result.get("data", []))
        annotations = result.get("annotations", {})
        return df, annotations

    # ------------------------------------------------------------------
    # Convenience wrappers
    # ------------------------------------------------------------------

    def fetch_annual_imports(
        self,
        cube: str,
        importer_id: str,
        hs_level: str,
        product_id: str | int,
        exporter_id: str | None = None,
        num_years: int = 3,
    ) -> tuple[pd.DataFrame, dict]:
        """
        Fetch annual bilateral import data.

        When *exporter_id* is ``None`` data for **all** exporters is returned
        so that alternative-source ranking can be computed downstream.
        """
        drilldowns = ["Year", "Importer Country", "Exporter Country", hs_level]
        measures = ["Trade Value", "Quantity"]

        include: dict[str, str | int] = {
            "Importer Country": importer_id,
            hs_level: product_id,
        }
        if exporter_id:
            include["Exporter Country"] = exporter_id

        try:
            return self.fetch_trade_data(
                cube=cube,
                drilldowns=drilldowns,
                measures=measures,
                include=include,
                time=f"Year.latest.{num_years}",
                sort="Trade Value.desc",
                limit=50000,
            )
        except OECError:
            # Quantity measure may not exist in some cubes — retry without it
            return self.fetch_trade_data(
                cube=cube,
                drilldowns=drilldowns,
                measures=["Trade Value"],
                include=include,
                time=f"Year.latest.{num_years}",
                sort="Trade Value.desc",
                limit=50000,
            )

    # 24 countries that directly report customs data to trade_country_m_hs.
    # For these countries the monthly aggregate data is complete and fresh.
    ORIGIN_COUNTRIES = frozenset([
        "saarg", "eubel", "sabra", "nacan", "sachl", "asche",
        "eudeu", "eudnk", "saecu", "euesp", "eugbr", "euita",
        "asjpn", "askor", "asmys", "saper", "asphl", "euprt",
        "asqat", "eurus", "eusvk", "euswe", "nausa", "afzaf",
    ])

    # HS-code mapping: BACI uses section-prefixed IDs (e.g. 21001),
    # trade_country_m_hs uses standard HS codes as strings (e.g. "1001").
    @staticmethod
    def _baci_to_hs_code(baci_id: int | str) -> str:
        """Strip the leading HS-section digit(s) from a BACI product ID."""
        s = str(baci_id)
        # BACI HS4 IDs are 5-6 digits: 1-2 section digits + 4-digit HS code
        # e.g. 21001 → section=2, HS4=1001; 178703 → section=17, HS4=8703
        if len(s) == 5:
            return s[1:]          # 21001 → 1001
        if len(s) == 6:
            return s[2:]          # 178703 → 8703
        return s                  # fallback

    def fetch_monthly_aggregate(
        self,
        importer_id: str,
        hs_level: str,
        product_id: str | int,
        num_months: int = 6,
    ) -> tuple[pd.DataFrame, dict, str]:
        """
        Fetch fresh aggregate monthly imports from ``trade_country_m_hs``.

        Only reliable for the 24 :pyattr:`ORIGIN_COUNTRIES`.
        Returns *(DataFrame, annotations, data_note)*.
        """
        hs_code = self._baci_to_hs_code(product_id)
        official_hs = f"{hs_level} Official"

        df, ann = self.fetch_trade_data(
            cube="trade_country_m_hs",
            drilldowns=["Time", "Country", official_hs],
            measures=["Trade Value", "Quantity"],
            include={"Country": importer_id, official_hs: hs_code, "Trade Flow": 1},
            time=f"Time.latest.{num_months}",
            sort="Time.desc",
            limit=200,
        )

        if not df.empty:
            df = df.rename(columns={
                "Time": "Month",
                official_hs + " ID": f"{hs_level} ID",
                official_hs: hs_level,
            })

        is_origin = importer_id in self.ORIGIN_COUNTRIES
        note = (
            "Source: national customs data (complete)"
            if is_origin
            else "Source: mirror data from 24 reporter countries (partial coverage)"
        )
        return df, ann, note

    def fetch_comtrade_mirror_monthly(
        self,
        importer_id: str,
        hs_level: str,
        product_id: str | int,
        exporter_id: str | None = None,
        num_months: int = 6,
    ) -> tuple[pd.DataFrame, dict]:
        """
        Fetch monthly data via mirror reports: other countries' **exports**
        to *importer_id*.

        This gives bilateral detail and realistic values for countries
        that don't report monthly data themselves.
        """
        cube = "trade_i_comtrade_m_hs"
        drilldowns = ["Time", "Reporter Country", "Partner Country", hs_level]
        measures = ["Trade Value"]

        include: dict[str, str | int] = {
            "Partner Country": importer_id,
            hs_level: product_id,
            "Trade Flow": 2,  # 2 = Exports (mirror)
        }
        if exporter_id:
            include["Reporter Country"] = exporter_id

        df, ann = self.fetch_trade_data(
            cube=cube,
            drilldowns=drilldowns,
            measures=measures,
            include=include,
            time=f"Time.latest.{num_months}",
            sort="Trade Value.desc",
            limit=50000,
        )

        if not df.empty:
            # Rename so that Reporter = Exporter (the mirror partner),
            # Partner = Importer (the country we care about)
            df = df.rename(columns={
                "Reporter Country ID": "Exporter Country ID",
                "Reporter Country": "Exporter Country",
                "Partner Country ID": "Importer Country ID",
                "Partner Country": "Importer Country",
                "Time ID": "Month ID",
                "Time": "Month",
            })

        return df, ann

    def fetch_best_monthly(
        self,
        importer_id: str,
        hs_level: str,
        product_id: str | int,
        exporter_id: str | None = None,
        num_months: int = 6,
    ) -> tuple[pd.DataFrame, str]:
        """
        Smart monthly fetch — picks the best available source.

        For the 24 origin countries → ``trade_country_m_hs`` (fresh aggregate).
        For others → Comtrade mirror data (bilateral, older but realistic).

        Returns *(DataFrame, human-readable source note)*.
        """
        # Strategy 1: if origin country, use the fresh aggregate cube
        if importer_id in self.ORIGIN_COUNTRIES:
            try:
                df, _, note = self.fetch_monthly_aggregate(
                    importer_id, hs_level, product_id, num_months,
                )
                if not df.empty:
                    return df, note
            except OECError:
                pass

        # Strategy 2: Comtrade mirror (partners' exports TO this country)
        try:
            df, _ = self.fetch_comtrade_mirror_monthly(
                importer_id, hs_level, product_id, exporter_id, num_months,
            )
            if not df.empty:
                return df, "Source: Comtrade mirror data (partners' reported exports to this country)"
        except OECError:
            pass

        # Strategy 3: last resort — Comtrade direct (country's own report)
        try:
            cube = "trade_i_comtrade_m_hs"
            drilldowns = ["Time", "Reporter Country", "Partner Country", hs_level]
            include: dict[str, str | int] = {
                "Reporter Country": importer_id,
                hs_level: product_id,
                "Trade Flow": 1,
            }
            if exporter_id:
                include["Partner Country"] = exporter_id

            df, _ = self.fetch_trade_data(
                cube=cube, drilldowns=drilldowns, measures=["Trade Value"],
                include=include, time=f"Time.latest.{num_months}",
                sort="Trade Value.desc", limit=50000,
            )
            if not df.empty:
                df = df.rename(columns={
                    "Reporter Country ID": "Importer Country ID",
                    "Reporter Country": "Importer Country",
                    "Partner Country ID": "Exporter Country ID",
                    "Partner Country": "Exporter Country",
                    "Time ID": "Month ID",
                    "Time": "Month",
                })
                return df, "Source: Comtrade direct reporting (may be dated)"
        except OECError:
            pass

        return pd.DataFrame(), "No monthly data available for this country/product."
