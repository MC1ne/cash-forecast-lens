"""Creates the sample data: half a year of invoices and payments of a made-up
machine builder ("Muster Maschinenbau GmbH"). All companies and amounts are fictional.

Run:  python scripts/make_sample_data.py
Writes data/sample_payments.csv and data/sample_payments.xlsx.

The data has the same columns a company would export from its accounting system
(open item list of receivables and payables plus bank payments):

    invoice_date, due_date, paid_date, counterparty, category, amount, currency

amount is signed (+ money in, - money out). An empty paid_date means the invoice is still open.
"""

import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

random.seed(42)

START = date(2026, 6, 1)
AS_OF = date(2026, 12, 21)  # Monday: the forecast starts here, so payments up to Friday 18.12. are known
OUT = Path(__file__).resolve().parent.parent / "data"

# name, category, currency, average invoice amount, every n weeks, payment terms (days), average days late
CUSTOMERS = [
    ("Alpenwerk Fahrzeugbau AG", 52_000, "EUR", 1, 30, 2),
    ("Nordlicht Logistik GmbH", 40_000, "EUR", 1, 45, 12),
    ("Brennerbahn Systeme GmbH", 31_000, "EUR", 1, 30, 5),
    ("Great Lakes Equipment Inc.", 60_000, "USD", 1, 60, 8),
    ("Thames Rail Components Ltd", 44_000, "GBP", 2, 30, 3),
]
SUPPLIERS = [
    ("Metallhandel Sued GmbH", "Raw materials", 74_000, "EUR", 1, 30),
    ("Pacific Alloys Corp.", "Raw materials", 64_000, "USD", 2, 45),
    ("Elektrokomponenten Weber KG", "Components", 29_000, "EUR", 1, 30),
    ("Spedition Kraus GmbH", "Logistics", 9_500, "EUR", 1, 14),
]
# name, category, amount, day of month, random spread
MONTHLY = [
    ("Employees (salaries)", "Payroll", 185_000, 25, 2_500),
    ("Gewerbepark Ost GmbH", "Rent", 24_000, 1, 0),
    ("Finanzamt (VAT)", "Taxes", 36_000, 10, 8_000),
    ("Hausbank (loan repayment)", "Loan", 15_000, 28, 0),
]


def workday(d: date) -> date:
    """Banks do not pay on weekends: move Saturday and Sunday to Monday."""
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def row(invoice: date, due: date, paid: date | None, name: str, category: str, amount: float, currency: str) -> dict:
    is_paid = paid is not None and paid < AS_OF
    return {
        "invoice_date": invoice.isoformat(),
        "due_date": due.isoformat(),
        "paid_date": paid.isoformat() if is_paid else "",
        "counterparty": name,
        "category": category,
        "amount": round(amount, 2),
        "currency": currency,
    }


def invoices() -> list[dict]:
    rows = []
    mondays = [START + timedelta(weeks=w) for w in range((AS_OF - START).days // 7)]
    for i, monday in enumerate(mondays):
        for name, avg, currency, every, terms, late in CUSTOMERS:
            if i % every:
                continue
            invoice = monday + timedelta(days=random.randint(0, 4))
            due = invoice + timedelta(days=terms)
            paid = workday(due + timedelta(days=round(random.gauss(late, 3))))
            rows.append(row(invoice, due, paid, name, "Customer receipts", avg * random.uniform(0.8, 1.2), currency))
        for name, category, avg, currency, every, terms in SUPPLIERS:
            if i % every:
                continue
            invoice = monday + timedelta(days=random.randint(0, 4))
            due = invoice + timedelta(days=terms)
            paid = workday(due + timedelta(days=random.randint(-1, 1)))
            rows.append(row(invoice, due, paid, name, category, -avg * random.uniform(0.85, 1.15), currency))
    return rows


def monthly_payments() -> list[dict]:
    rows = []
    month = START
    while month < AS_OF:
        for name, category, amount, day, spread in MONTHLY:
            d = month.replace(day=day)
            if d < AS_OF:
                rows.append(row(d, d, d, name, category, -(amount + random.uniform(-spread, spread)), "EUR"))
        month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    return rows


def one_offs() -> list[dict]:
    # A new milling machine, invoiced on delivery and due end of January: the big outflow in the forecast.
    return [row(date(2026, 12, 1), date(2027, 1, 29), None, "Werkzeugmaschinen Bauer GmbH", "Capex", -350_000, "EUR")]


def main() -> None:
    data = pd.DataFrame(invoices() + monthly_payments() + one_offs()).sort_values(["invoice_date", "counterparty"])
    OUT.mkdir(exist_ok=True)
    data.to_csv(OUT / "sample_payments.csv", index=False)
    excel = data.copy()  # in Excel, store real dates instead of text
    for column in ["invoice_date", "due_date", "paid_date"]:
        excel[column] = pd.to_datetime(excel[column], errors="coerce").dt.date
    excel.to_excel(OUT / "sample_payments.xlsx", index=False, sheet_name="Payments")
    print(f"{len(data)} rows, {(data['paid_date'] == '').sum()} open items")


if __name__ == "__main__":
    main()
