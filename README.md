# Cash Forecast Lens

![tests](../../actions/workflows/tests.yml/badge.svg)

A small treasury tool: it forecasts a company's bank balance for the next **13 weeks** from its open
invoices and past payments, shows liquidity and working capital key figures, tests an FX, commodity
and payment-delay scenario, and exports an Excel report.

You upload the payments as Excel or CSV (sample data of a made-up machine builder is included),
the app stores them in SQLite and shows the forecast on a small web page. It runs with one Docker command.

![Dashboard](docs/screenshot.png)

## Why

A company can be profitable and still run out of cash, for example when customers pay late while
salaries and a large machine purchase are due in the same weeks. A **13-week cash flow forecast** is the
standard treasury tool to see this early: week by week, which payments come in, which go out, and
whether the balance stays above the minimum cash and within the credit line.

## What it does

| Part | Technology | File |
|---|---|---|
| Reads uploaded payments (CSV or Excel) and checks them | pandas, openpyxl | `app/importer.py` |
| Stores them, one row per invoice or payment | SQLite | `app/database.py` |
| Forecasts the cash flows of the next 13 weeks | pandas | `app/forecast.py` |
| Calculates liquidity and working capital figures (DSO, DPO, aging) | pandas | `app/kpis.py` |
| Writes an Excel report with formulas, pivot tables and a chart | openpyxl | `app/report.py` |
| Serves a REST API and a dashboard | FastAPI, Jinja2 HTML, Chart.js | `app/main.py`, `app/templates/`, `app/static/` |
| Runs anywhere | Docker, Docker Compose | `Dockerfile`, `docker-compose.yml` |
| Tests on every push | pytest, GitHub Actions | `tests/`, `.github/workflows/` |

## Quick start

With Docker:

```bash
docker compose up --build
```

Then open http://localhost:8000. The sample data is loaded on the first start.

Without Docker (Python 3.11+):

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload  # start the web app
pytest                         # run the tests
```

## Input data

One row per invoice or payment, as you would export it from an accounting system
(open item list plus bank payments). Download the template on the page or use `data/sample_payments.csv`.

| Column | Example | Meaning |
|---|---|---|
| `invoice_date` | 2026-12-01 | Date of the invoice |
| `due_date` | 2026-12-31 | When it has to be paid |
| `paid_date` | 2027-01-05 or empty | When it was paid. Empty = still open |
| `counterparty` | Alpenwerk Fahrzeugbau AG | Customer or supplier |
| `category` | Customer receipts, Raw materials, Payroll, ... | Cash flow category |
| `amount` | 12500.00 or -8300.00 | + money in, - money out, in the original currency |
| `currency` | EUR, USD, GBP | Converted to EUR with planning rates |

CSV with `,` or `;` and German number formats (`1.234,56`) are accepted.

The sample data (`scripts/make_sample_data.py`) is half a year of invoices of a made-up company with
five customers (two pay in USD and GBP), four suppliers, payroll, rent, taxes, a loan, and a
350,000 EUR machine purchase due at the end of January. All names and amounts are fictional.

## How the forecast works

The forecast uses the **direct method**: it lists every payment expected in the next 13 weeks and adds
them up per week.

1. **Open items.** Customers pay on the due date plus their usual delay, learned from their past
   payments (a customer who paid 12 days late on average is expected 12 days after the due date).
   Suppliers are paid on the due date. Anything already overdue is expected in week 1.
2. **Recurring payments.** Payroll, rent, taxes and loan payments are projected monthly on the same
   day as the last payment, with the average of the last 3 amounts.
3. **Run rate.** Invoices for weeks 3 to 13 mostly do not exist yet, but the business goes on. So from
   week 3 on, customer receipts and supplier payments are at least the average weekly amount of the
   last 12 weeks.

Then the bank balance is rolled forward:

```
closing balance(week) = opening balance(week) + inflows(week) - outflows(week)
opening balance(week + 1) = closing balance(week)
```

All rules and assumptions (planning rates, recurring categories, number of weeks) are in `app/config.py`.

### Scenario

| Slider | What changes |
|---|---|
| USD and GBP vs. EUR | Foreign currency payments are worth more or less in EUR (+10% = the euro is 10% weaker) |
| Raw material prices | Raw material purchases cost more or less (commodity price risk) |
| Customers pay later | All customer receipts move later by that many days |

The chart shows the scenario next to the base forecast, so you can see how much buffer is left.

### Key figures

| Figure | Meaning |
|---|---|
| Lowest balance | Lowest weekly closing balance, and in which week |
| Headroom | Lowest balance + credit line: the cash that is really available |
| DSO | Days sales outstanding: days from customer invoice to payment (last 90 days, weighted by amount) |
| DPO | Days payables outstanding: days from supplier invoice to our payment |
| DSO - DPO | Days the company finances its customers itself |
| AR aging | Open customer invoices by customer and days overdue |

## Excel report

**Download Excel report** creates a workbook that a controller can check in Excel:

| Sheet | Content |
|---|---|
| Summary | Inputs (yellow cells) and key figures as formulas (`MIN`, `XLOOKUP`, `COUNTIF`) |
| Forecast | 13-week table. Each cell is a `SUMIFS` over the Cash flows sheet; balances are formulas; weeks below minimum cash turn red; line chart |
| Cash flows | Every expected payment behind the forecast, as an Excel table |
| Pivot by month | Actual payments per category and month (pivot table built with pandas) |
| AR aging | Open customer invoices by days overdue (pivot table built with pandas) |
| Transactions | The uploaded data as an Excel table; the EUR column uses `XLOOKUP` on Planning rates |
| Planning rates | The FX rates used |

Change the opening balance on the Summary sheet and all balances update. The Transactions and
Cash flows sheets are Excel tables, so **Insert > PivotTable** works on them directly.
`XLOOKUP` needs Excel 2021 or Microsoft 365.

## API

| Method | Path | Returns |
|---|---|---|
| GET | `/api/forecast` | Forecast, history, key figures. Query: `opening_balance`, `credit_line`, `min_cash`, `fx_shock_pct`, `commodity_shock_pct`, `delay_days` |
| GET | `/api/report.xlsx` | The Excel report (same query parameters) |
| POST | `/api/upload` | Upload a `.csv` or `.xlsx` file (replaces the data) |
| POST | `/api/reset` | Go back to the sample data |
| GET | `/api/sample.csv` | The sample data as a template |

Interactive docs: http://localhost:8000/docs

```bash
curl "localhost:8000/api/forecast?opening_balance=400000&delay_days=14"
curl -F "file=@my_payments.xlsx" localhost:8000/api/upload
```

## How the project was run

The work was planned as 12 user stories with acceptance criteria in three sprints (GitHub milestones).
Each commit closes its story, so the history reads sprint by sprint. Open stories form the backlog.
See the Issues and Milestones tabs. The code was written with an AI coding assistant.

## Limitations

- Planning rates, the opening balance, credit line and minimum cash are inputs, not live bank data.
- The run rate is a simple average. Seasonality (for example quiet weeks at Christmas) is not modelled.
- The bank balance before the forecast is calculated backwards from the opening balance, not read from bank statements.
- One company, one currency for reporting (EUR), no cash pooling between entities.

## Ideas for next steps

- Compare the forecast with what really happened (forecast accuracy per week).
- Read bank statements (CAMT.053) for the real opening balance.
- Live FX rates from the ECB instead of planning rates.

## License

MIT
