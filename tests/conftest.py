import pandas as pd
import pytest


def make_data(rows: list[dict]) -> pd.DataFrame:
    """Build a payments table like the importer returns it, from short dicts."""
    data = pd.DataFrame(rows)
    for column in ["invoice_date", "due_date", "paid_date"]:
        data[column] = pd.to_datetime(data.get(column))
    data["invoice_date"] = data["invoice_date"].fillna(data["due_date"])
    for column, default in [("counterparty", "Customer A"), ("currency", "EUR")]:
        data[column] = data[column].fillna(default) if column in data else default
    return data


@pytest.fixture()
def small_data() -> pd.DataFrame:
    """Last bank payment Friday 18.12.2026, so the forecast starts Monday 21.12.2026."""
    return make_data([
        # Customer A paid 7 days late twice before
        {"invoice_date": "2026-10-01", "due_date": "2026-11-01", "paid_date": "2026-11-08", "category": "Customer receipts", "amount": 1000.0},
        {"invoice_date": "2026-11-11", "due_date": "2026-12-11", "paid_date": "2026-12-18", "category": "Customer receipts", "amount": 3000.0},
        # Open invoice due Monday 04.01.2027: expected 7 days later, in the week of 11.01.2027
        {"invoice_date": "2026-12-04", "due_date": "2027-01-04", "category": "Customer receipts", "amount": 2000.0},
        # Overdue supplier invoice: expected in week 1
        {"invoice_date": "2026-11-01", "due_date": "2026-12-01", "counterparty": "Supplier B", "category": "Raw materials", "amount": -500.0},
        # Rent: three payments, projected on the 1st with the average of -1100
        {"due_date": "2026-10-01", "paid_date": "2026-10-01", "counterparty": "Landlord", "category": "Rent", "amount": -1000.0},
        {"due_date": "2026-11-01", "paid_date": "2026-11-01", "counterparty": "Landlord", "category": "Rent", "amount": -1000.0},
        {"due_date": "2026-12-01", "paid_date": "2026-12-01", "counterparty": "Landlord", "category": "Rent", "amount": -1300.0},
        # A US customer invoice in dollars
        {"invoice_date": "2026-12-10", "due_date": "2026-12-22", "counterparty": "US Corp", "category": "Customer receipts", "amount": 1080.0, "currency": "USD"},
    ])
