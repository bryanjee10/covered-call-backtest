"""Paths and fixed settings used by every script."""
import os
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("COVERED_CALLS_DATA", ROOT / "data"))
RAW = DATA / "raw"  # downloads, never edited
TABLES = DATA / "tables"  # small tables cut from the downloads
RESULTS = ROOT / "results"

QUOTES_START = pd.Timestamp("2019-02-09")  # first day with option quotes
BUILD_END = pd.Timestamp("2024-06-30")  # everything after this day was held back
DATA_END = pd.Timestamp("2026-12-11")

FEE = 0.0125  # $1.25 per contract, per share, each way
STOCKS_PER_YEAR = 60
