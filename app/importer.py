"""Reads an uploaded CSV or Excel file into a clean table (pandas DataFrame).

Checks the columns, turns text into dates and numbers, and stops with a clear
message if something is wrong, so bad data never reaches the forecast.
"""

import io

import pandas as pd

from app.config import PLANNING_RATES, REQUIRED_COLUMNS


class UploadError(ValueError):
    """Raised when an upload cannot be used. The message is shown to the user."""


def read_file(filename: str, content: bytes) -> pd.DataFrame:
    name = filename.lower()
    if name.endswith(".csv"):
        # sep=None lets pandas detect the separator: "," or ";" (German Excel saves CSV with ";")
        raw = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False, sep=None, engine="python")
    elif name.endswith((".xlsx", ".xlsm")):
        raw = pd.read_excel(io.BytesIO(content), dtype=str, keep_default_na=False)
    else:
        raise UploadError("Please upload a .csv or .xlsx file.")
    return clean(raw)


def clean(raw: pd.DataFrame) -> pd.DataFrame:
    data = raw.rename(columns=lambda c: str(c).strip().lower().replace(" ", "_"))
    missing = [c for c in REQUIRED_COLUMNS if c not in data.columns]
    if missing:
        raise UploadError(f"Missing columns: {', '.join(missing)}. Expected: {', '.join(REQUIRED_COLUMNS)}.")
    data = data[REQUIRED_COLUMNS].copy()
    data = data[data["amount"].astype(str).str.strip() != ""]  # skip empty lines
    if data.empty:
        raise UploadError("The file has no rows with an amount.")

    for column in ["invoice_date", "due_date", "paid_date"]:
        text = data[column].astype(str).str.strip().str[:10]  # Excel dates come as '2026-12-01 00:00:00'
        data[column] = pd.to_datetime(text.replace("", None), errors="coerce", format="mixed")
    bad_dates = data["due_date"].isna()
    if bad_dates.any():
        raise UploadError(f"{bad_dates.sum()} row(s) have no valid due_date, e.g. row {_row(data, bad_dates)}.")
    data["invoice_date"] = data["invoice_date"].fillna(data["due_date"])

    data["amount"] = pd.to_numeric(data["amount"].astype(str).map(_normalise_number), errors="coerce")
    if data["amount"].isna().any():
        raise UploadError(f"Some amounts are not numbers, e.g. row {_row(data, data['amount'].isna())}.")

    data["currency"] = data["currency"].astype(str).str.strip().str.upper()
    unknown = sorted(set(data["currency"]) - set(PLANNING_RATES))
    if unknown:
        raise UploadError(f"No planning rate for {', '.join(unknown)}. Add it to PLANNING_RATES in app/config.py.")

    for column in ["counterparty", "category"]:
        data[column] = data[column].astype(str).str.strip().replace("", "Unknown")
    return data.reset_index(drop=True)


def _normalise_number(text: str) -> str:
    """Accepts 1234.56, 1,234.56 and the German 1.234,56: whichever separator comes last is the decimal one."""
    text = text.strip().replace(" ", "").replace("€", "")
    if text.rfind(",") > text.rfind("."):
        return text.replace(".", "").replace(",", ".")
    return text.replace(",", "")


def _row(data: pd.DataFrame, mask: pd.Series) -> int:
    """Row number as the user sees it in Excel (header is row 1)."""
    return int(data.index[mask][0]) + 2
