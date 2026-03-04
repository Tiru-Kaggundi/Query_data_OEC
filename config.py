"""Configuration constants for the OEC Trade Analysis Tool."""

OEC_API_BASE = "https://api-v2.oec.world/tesseract"

# Annual BACI cubes by HS revision (most-to-least recent)
ANNUAL_CUBES = {
    "HS22 (2022-2024)": "trade_i_baci_a_22",
    "HS17 (2017-2024)": "trade_i_baci_a_17",
    "HS12 (2012-2024)": "trade_i_baci_a_12",
    "HS07 (2007-2024)": "trade_i_baci_a_07",
    "HS02 (2002-2024)": "trade_i_baci_a_02",
    "HS96 (1996-2024)": "trade_i_baci_a_96",
    "HS92 (1995-2024)": "trade_i_baci_a_92",
}

DEFAULT_CUBE_KEY = "HS92 (1995-2024)"

PRODUCT_LEVELS = ["HS2", "HS4", "HS6"]
DEFAULT_PRODUCT_LEVEL = "HS4"

DEFAULT_NUM_YEARS = 3
DEFAULT_NUM_MONTHS = 6
DEFAULT_TOP_SOURCES = 10
