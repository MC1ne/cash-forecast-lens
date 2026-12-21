"""Excel report with openpyxl.

The workbook is built so a controller can check every number in Excel:

Summary          inputs (opening balance, credit line, minimum cash) and key figures as formulas
Forecast         13-week table: each cell is a SUMIFS over the "Cash flows" sheet, balances are formulas
Cash flows       every expected payment of the forecast (the data behind the Forecast sheet)
Pivot by month   actual payments per category and month (pivot table made with pandas)
AR aging         open customer invoices by customer and days overdue (pivot table)
Transactions     the uploaded data as an Excel table; the EUR column uses XLOOKUP on "Planning rates"
Planning rates   the FX rates used

Change the opening balance on the Summary sheet and all balances update.
"""

import io

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from app.config import PLANNING_RATES
from app.forecast import Forecast, Scenario, to_eur
from app.kpis import receivables_aging, working_capital

EUR = '#,##0;[Red]-#,##0'
DATE = "DD.MM.YYYY"
BOLD = Font(bold=True)
HEADER_FILL = PatternFill("solid", fgColor="DDE3EA")
INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")
RED_FILL = PatternFill("solid", fgColor="F4CCCC")


def build_report(data: pd.DataFrame, forecast: Forecast, opening_balance: float, credit_line: float,
                 min_cash: float, scenario: Scenario) -> bytes:
    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    flows_sheet = wb.create_sheet("Cash flows")
    forecast_sheet = wb.create_sheet("Forecast", 1)

    n_flows = _cash_flows_sheet(flows_sheet, forecast)
    closing_row = _forecast_sheet(forecast_sheet, forecast, n_flows)
    _summary_sheet(summary, data, forecast, opening_balance, credit_line, min_cash, scenario, closing_row)
    _pivot_sheet(wb.create_sheet("Pivot by month"), _monthly_pivot(data, forecast.as_of), "Actual payments in EUR by category and month")
    _pivot_sheet(wb.create_sheet("AR aging"), receivables_aging(data, forecast.as_of), "Open customer invoices in EUR by days overdue")
    _transactions_sheet(wb.create_sheet("Transactions"), data)
    _rates_sheet(wb.create_sheet("Planning rates"))

    wb.calculation.fullCalcOnLoad = True  # Excel calculates all formulas when the file is opened
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _header(ws, row: int, values: list) -> None:
    for col, value in enumerate(values, start=1):
        cell = ws.cell(row=row, column=col, value=value)
        cell.font, cell.fill = BOLD, HEADER_FILL


def _widths(ws, widths: dict[str, int]) -> None:
    for col, width in widths.items():
        ws.column_dimensions[col].width = width


def _add_table(ws, name: str, rows: int, cols: int) -> None:
    """Format a range as an Excel table: filter buttons, and Insert > PivotTable picks it up directly."""
    table = Table(displayName=name, ref=f"A1:{get_column_letter(cols)}{rows + 1}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    ws.add_table(table)


def _cash_flows_sheet(ws, forecast: Forecast) -> int:
    columns = ["Date", "Week", "Category", "Counterparty", "Currency", "Amount", "Amount EUR", "Source"]
    _header(ws, 1, columns)
    flows = forecast.flows.sort_values(["date", "category"])
    for r, flow in enumerate(flows.itertuples(), start=2):
        week = flow.date.to_period("W-SUN").start_time
        values = [flow.date.date(), week.date(), flow.category, flow.counterparty, flow.currency,
                  flow.amount, flow.amount_eur, flow.source]
        for c, value in enumerate(values, start=1):
            ws.cell(row=r, column=c, value=value)
        ws.cell(row=r, column=1).number_format = ws.cell(row=r, column=2).number_format = DATE
        ws.cell(row=r, column=6).number_format = ws.cell(row=r, column=7).number_format = EUR
    _add_table(ws, "CashFlows", len(flows), len(columns))
    _widths(ws, {"A": 12, "B": 12, "C": 18, "D": 32, "E": 10, "F": 14, "G": 14, "H": 12})
    ws.freeze_panes = "A2"
    return len(flows)


def _forecast_sheet(ws, forecast: Forecast, n_flows: int) -> int:
    weeks = len(forecast.week_starts)
    last_col = get_column_letter(weeks + 1)
    _header(ws, 1, ["Week"] + [f"CW {d.isocalendar().week}" for d in forecast.week_starts])
    ws.cell(row=2, column=1, value="Week starting").font = BOLD
    for i, start in enumerate(forecast.week_starts, start=2):
        ws.cell(row=2, column=i, value=start.date()).number_format = DATE

    ws.cell(row=3, column=1, value="Opening balance").font = BOLD
    first_cat = 4
    categories = list(forecast.table.index)
    last_cat = first_cat + len(categories) - 1
    inflow_row, outflow_row, net_row, closing_row, headroom_row = (last_cat + 1 + i for i in range(5))

    # Cash flows sheet columns: B = week, C = category, G = amount EUR
    end = n_flows + 1
    sumifs = "=SUMIFS('Cash flows'!$G$2:$G${end},'Cash flows'!$C$2:$C${end},$A{row},'Cash flows'!$B$2:$B${end},{col}$2)"
    for r, category in enumerate(categories, start=first_cat):
        ws.cell(row=r, column=1, value=category)
        for c in range(2, weeks + 2):
            ws.cell(row=r, column=c, value=sumifs.format(end=end, row=r, col=get_column_letter(c)))

    labels = {inflow_row: "Total inflows", outflow_row: "Total outflows", net_row: "Net cash flow",
              closing_row: "Closing balance", headroom_row: "Headroom incl. credit line"}
    for r, label in labels.items():
        ws.cell(row=r, column=1, value=label).font = BOLD
    for c in range(2, weeks + 2):
        col = get_column_letter(c)
        cats = f"{col}{first_cat}:{col}{last_cat}"
        ws[f"{col}3"] = "=Summary!$B$5" if c == 2 else f"={get_column_letter(c - 1)}{closing_row}"
        ws[f"{col}{inflow_row}"] = f'=SUMIF({cats},">0")'
        ws[f"{col}{outflow_row}"] = f'=SUMIF({cats},"<0")'
        ws[f"{col}{net_row}"] = f"={col}{inflow_row}+{col}{outflow_row}"
        ws[f"{col}{closing_row}"] = f"={col}3+{col}{net_row}"
        ws[f"{col}{headroom_row}"] = f"={col}{closing_row}+Summary!$B$6"
        for r in range(3, headroom_row + 1):
            ws[f"{col}{r}"].number_format = EUR
        ws[f"{col}{closing_row}"].font = BOLD

    # Red when the closing balance is below the minimum cash on the Summary sheet
    ws.conditional_formatting.add(f"B{closing_row}:{last_col}{closing_row}",
                                  CellIsRule(operator="lessThan", formula=["Summary!$B$7"], fill=RED_FILL))
    _widths(ws, {"A": 26} | {get_column_letter(c): 12 for c in range(2, weeks + 2)})
    ws.freeze_panes = "B3"

    chart = LineChart()
    chart.title, chart.y_axis.title, chart.height, chart.width = "Closing balance (EUR)", "EUR", 8, 24
    chart.add_data(Reference(ws, min_col=1, max_col=weeks + 1, min_row=closing_row), titles_from_data=True, from_rows=True)
    chart.set_categories(Reference(ws, min_col=2, max_col=weeks + 1, min_row=1))
    ws.add_chart(chart, f"A{headroom_row + 3}")
    return closing_row


def _summary_sheet(ws, data, forecast: Forecast, opening_balance, credit_line, min_cash, scenario: Scenario,
                   closing_row: int) -> None:
    last_col = get_column_letter(len(forecast.week_starts) + 1)
    closing = f"Forecast!$B${closing_row}:${last_col}${closing_row}"
    dates = f"Forecast!$B$2:${last_col}$2"
    wc = working_capital(data, forecast.as_of)
    ws["A1"] = "13-week cash forecast"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"Forecast starts {forecast.as_of:%d.%m.%Y}. Amounts in EUR at planning rates."

    rows = [
        (4, "Inputs (change the yellow cells)", None, None),
        (5, "Opening balance", opening_balance, EUR),
        (6, "Credit line", credit_line, EUR),
        (7, "Minimum cash", min_cash, EUR),
        (9, "Scenario in this report", None, None),
        (10, "FX: foreign currencies vs. EUR (%)", scenario.fx_shock_pct, "0.0"),
        (11, "Commodity prices (%)", scenario.commodity_shock_pct, "0.0"),
        (12, "Extra customer payment delay (days)", scenario.delay_days, "0"),
        (14, "Liquidity (formulas on the Forecast sheet)", None, None),
        (15, "Lowest closing balance", f"=MIN({closing})", EUR),
        (16, "Week of lowest balance", f"=_xlfn.XLOOKUP(B15,{closing},{dates})", DATE),
        (17, "Closing balance week 13", f"=INDEX({closing},COLUMNS({closing}))", EUR),
        (18, "Headroom incl. credit line", "=B15+B6", EUR),
        (19, "Weeks below minimum cash", f'=COUNTIF({closing},"<"&B7)', "0"),
        (21, "Working capital (last 90 days)", None, None),
        (22, "DSO: days to get paid by customers", wc["dso_days"], "0.0"),
        (23, "DPO: days until we pay suppliers", wc["dpo_days"], "0.0"),
        (24, "DSO - DPO: days we finance customers", wc["cash_gap_days"], "0.0"),
        (25, "Average customer delay after due date (days)", wc["avg_customer_delay_days"], "0.0"),
        (26, "Open receivables", wc["open_receivables"], EUR),
        (27, "  of which overdue", wc["overdue_receivables"], EUR),
        (28, "Open payables", wc["open_payables"], EUR),
    ]
    for row, label, value, fmt in rows:
        ws.cell(row=row, column=1, value=label).font = BOLD if value is None else Font()
        if value is not None:
            ws.cell(row=row, column=2, value=value).number_format = fmt
    for row in (5, 6, 7):
        ws.cell(row=row, column=2).fill = INPUT_FILL
    _widths(ws, {"A": 44, "B": 16})


def _monthly_pivot(data: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    paid = data[data["paid_date"].notna() & (data["paid_date"] < as_of)].copy()
    paid["EUR"] = to_eur(paid["amount"], paid["currency"])
    paid["Month"] = paid["paid_date"].dt.strftime("%Y-%m")
    return paid.pivot_table(index="category", columns="Month", values="EUR", aggfunc="sum",
                            fill_value=0.0, margins=True, margins_name="Total").round(2)


def _pivot_sheet(ws, table: pd.DataFrame, title: str) -> None:
    ws["A1"] = title
    ws["A1"].font = Font(bold=True, size=12)
    _header(ws, 3, [table.index.name or ""] + [str(c) for c in table.columns])
    for r, (label, values) in enumerate(table.iterrows(), start=4):
        ws.cell(row=r, column=1, value=str(label)).font = BOLD if label == "Total" else Font()
        for c, value in enumerate(values, start=2):
            ws.cell(row=r, column=c, value=float(value)).number_format = EUR
    _widths(ws, {"A": 30} | {get_column_letter(c): 13 for c in range(2, len(table.columns) + 2)})


def _transactions_sheet(ws, data: pd.DataFrame) -> None:
    columns = ["Invoice date", "Due date", "Paid date", "Counterparty", "Category", "Amount", "Currency", "Amount EUR"]
    _header(ws, 1, columns)
    rates = f"'Planning rates'!$A$2:$A${len(PLANNING_RATES) + 1}", f"'Planning rates'!$B$2:$B${len(PLANNING_RATES) + 1}"
    for r, item in enumerate(data.itertuples(), start=2):
        dates = [item.invoice_date, item.due_date, item.paid_date]
        for c, value in enumerate(dates, start=1):
            if pd.notna(value):
                ws.cell(row=r, column=c, value=value.date()).number_format = DATE
        ws.cell(row=r, column=4, value=item.counterparty)
        ws.cell(row=r, column=5, value=item.category)
        ws.cell(row=r, column=6, value=item.amount).number_format = EUR
        ws.cell(row=r, column=7, value=item.currency)
        # Look up the planning rate of the row's currency and convert to EUR
        ws.cell(row=r, column=8, value=f"=F{r}/_xlfn.XLOOKUP(G{r},{rates[0]},{rates[1]})").number_format = EUR
    _add_table(ws, "Transactions", len(data), len(columns))
    _widths(ws, {"A": 12, "B": 12, "C": 12, "D": 32, "E": 18, "F": 14, "G": 10, "H": 14})
    ws.freeze_panes = "A2"


def _rates_sheet(ws) -> None:
    _header(ws, 1, ["Currency", "Units per 1 EUR"])
    for r, (currency, rate) in enumerate(PLANNING_RATES.items(), start=2):
        ws.cell(row=r, column=1, value=currency)
        ws.cell(row=r, column=2, value=rate)
    _widths(ws, {"A": 12, "B": 16})

