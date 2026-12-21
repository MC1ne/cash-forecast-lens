"""Settings for the cash forecast.

Everything a treasurer would want to tune lives here, so the rules of the forecast
are visible in one place instead of being hidden in the code.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("CASH_LENS_DB", BASE_DIR / "data" / "cash_lens.db"))
SAMPLE_PATH = BASE_DIR / "data" / "sample_payments.csv"

# Reporting currency. All amounts are converted into it.
BASE_CURRENCY = "EUR"

# Planning rates: how many units of a currency you get for 1 EUR.
# Companies fix such rates for their budget ("Planrate" / "Budgetkurs").
# These are assumptions, not market data. Change them here.
PLANNING_RATES = {"EUR": 1.0, "USD": 1.08, "GBP": 0.85}

# Length of the forecast in weeks (the classic 13-week cash flow forecast = one quarter).
WEEKS = 13

# Categories that are paid once a month and are projected from the last payments
# (same day of the month, average of the last 3 amounts).
RECURRING_CATEGORIES = {"Payroll", "Rent", "Taxes", "Loan"}

# Purchases whose price follows raw material (commodity) prices. The commodity
# scenario changes these outflows.
COMMODITY_CATEGORIES = {"Raw materials"}

# Customer receipts and supplier payments: in the first weeks almost everything that
# will be paid is already invoiced, so only open items count. After that, new invoices
# will come, so each week is at least the usual weekly amount (run rate).
KNOWN_WEEKS = 2
RUN_RATE_WEEKS = 12

# Defaults for the dashboard inputs (the sample company's bank situation).
DEFAULT_OPENING_BALANCE = 520_000.0
DEFAULT_CREDIT_LINE = 500_000.0
DEFAULT_MIN_CASH = 200_000.0

# Columns an uploaded file must have. amount is signed: + money in, - money out.
REQUIRED_COLUMNS = ["invoice_date", "due_date", "paid_date", "counterparty", "category", "amount", "currency"]
