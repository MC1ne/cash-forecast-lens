import io

import pandas as pd
import pytest

from app.importer import UploadError, read_file

HEADER = "invoice_date;due_date;paid_date;counterparty;category;amount;currency\n"


def test_german_csv_with_semicolons_and_comma_decimals():
    content = (HEADER + "2026-12-01;2026-12-31;;Kunde A;Customer receipts;1.234,56;eur\n").encode()
    data = read_file("payments.csv", content)
    assert data.loc[0, "amount"] == 1234.56
    assert data.loc[0, "currency"] == "EUR"
    assert pd.isna(data.loc[0, "paid_date"])


def test_excel_upload():
    frame = pd.DataFrame([{"invoice_date": "2026-12-01", "due_date": "2026-12-31", "paid_date": None,
                           "counterparty": "A", "category": "Customer receipts", "amount": 100, "currency": "USD"}])
    buffer = io.BytesIO()
    frame.to_excel(buffer, index=False)
    data = read_file("payments.xlsx", buffer.getvalue())
    assert data.loc[0, "due_date"] == pd.Timestamp("2026-12-31")


def test_missing_column_is_reported():
    with pytest.raises(UploadError, match="Missing columns: currency"):
        read_file("x.csv", b"invoice_date,due_date,paid_date,counterparty,category,amount\n2026-12-01,2026-12-31,,A,B,1\n")


def test_unknown_currency_is_reported():
    content = (HEADER + "2026-12-01;2026-12-31;;A;B;100;CHF\n").encode()
    with pytest.raises(UploadError, match="CHF"):
        read_file("x.csv", content)


def test_wrong_file_type():
    with pytest.raises(UploadError):
        read_file("x.pdf", b"%PDF")
