"""13-week cash forecast (direct method).

The forecast lists every payment we expect in the next 13 weeks, then adds them up per week:

1. Open items: invoices that are not paid yet.
   - Customers pay on the due date plus their usual delay (learned from their past payments).
   - We pay suppliers on the due date.
   - Anything already overdue is expected in week 1.
2. Recurring payments (payroll, rent, taxes, loan): projected monthly on the same day as the
   last payment, with the average of the last 3 amounts.
3. Run rate top-up: from week 3 on, customer receipts and supplier payments are at least the
   usual weekly amount of the last 12 weeks. Invoices for those weeks do not exist yet, but the
   business will go on.

Then a scenario can change the expected payments (FX rate, commodity prices, customer delays),
everything is converted to EUR with the planning rates, and a running bank balance is calculated:

    closing balance(week) = opening balance(week) + inflows(week) + outflows(week)
"""

from dataclasses import dataclass

import pandas as pd

from app.config import (
    COMMODITY_CATEGORIES,
    KNOWN_WEEKS,
    PLANNING_RATES,
    RECURRING_CATEGORIES,
    RUN_RATE_WEEKS,
    WEEKS,
)

DAY = pd.Timedelta(days=1)
WEEK = pd.Timedelta(weeks=1)


@dataclass(frozen=True)
class Scenario:
    fx_shock_pct: float = 0.0  # +10 = foreign currencies are worth 10% more in EUR (the euro gets weaker)
    commodity_shock_pct: float = 0.0  # +20 = raw material purchases cost 20% more
    delay_days: int = 0  # customers pay this many days later than usual


@dataclass
class Forecast:
    as_of: pd.Timestamp  # Monday the forecast starts
    week_starts: list[pd.Timestamp]
    flows: pd.DataFrame  # every expected payment, in original currency and in EUR
    table: pd.DataFrame  # EUR per category (rows) and week (columns)
    balances: pd.DataFrame  # opening, inflows, outflows, net, closing per week


def as_of_date(data: pd.DataFrame) -> pd.Timestamp:
    """The forecast starts on the Monday after the last known bank payment."""
    last_paid = data["paid_date"].max()
    if pd.isna(last_paid):
        last_paid = pd.Timestamp.today().normalize()
    return last_paid + pd.Timedelta(days=7 - last_paid.weekday())


def to_eur(amount: pd.Series, currency: pd.Series, fx_shock_pct: float = 0.0) -> pd.Series:
    rate = currency.map(PLANNING_RATES)
    shock = (currency != "EUR") * fx_shock_pct / 100
    return amount / rate * (1 + shock)


def customer_delays(data: pd.DataFrame) -> tuple[dict[str, float], float]:
    """Average days between due date and payment, per customer and overall."""
    paid = data[(data["amount"] > 0) & data["paid_date"].notna()]
    days = (paid["paid_date"] - paid["due_date"]).dt.days
    overall = float(days.mean()) if len(days) else 0.0
    return days.groupby(paid["counterparty"]).mean().to_dict(), overall


def open_items(data: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    items = data[data["paid_date"].isna()].copy()
    per_customer, overall = customer_delays(data)
    delay = items["counterparty"].map(per_customer).fillna(overall).round()
    is_receivable = items["amount"] > 0
    items["date"] = items["due_date"] + pd.to_timedelta(delay.where(is_receivable, 0), unit="D")
    items["date"] = items["date"].clip(lower=as_of)  # overdue: expect it now
    items["source"] = "Open item"
    return items


def recurring_payments(data: pd.DataFrame, as_of: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    paid = data[data["category"].isin(RECURRING_CATEGORIES) & data["paid_date"].notna()]
    rows = []
    for (category, counterparty, currency), group in paid.groupby(["category", "counterparty", "currency"]):
        group = group.sort_values("paid_date")
        amount = group["amount"].tail(3).mean()
        last = group["paid_date"].iloc[-1]
        month = last.to_period("M") + 1
        while month.start_time < end:
            day = min(last.day, month.days_in_month)
            date = pd.Timestamp(year=month.year, month=month.month, day=day)
            if as_of <= date < end:
                rows.append({"date": date, "category": category, "counterparty": counterparty,
                             "currency": currency, "amount": round(amount, 2), "source": "Recurring"})
            month += 1
    return pd.DataFrame(rows)


def run_rate_top_up(data: pd.DataFrame, known: pd.DataFrame, as_of: pd.Timestamp, week_starts) -> pd.DataFrame:
    """From week KNOWN_WEEKS + 1 on, fill each week up to the usual weekly amount."""
    window_start = as_of - RUN_RATE_WEEKS * WEEK
    paid = data[data["paid_date"].notna() & ~data["category"].isin(RECURRING_CATEGORIES)
                & (data["paid_date"] >= window_start) & (data["paid_date"] < as_of)]
    run_rates = paid.groupby(["category", "currency"])["amount"].sum() / RUN_RATE_WEEKS

    rows = []
    for (category, currency), weekly in run_rates.items():
        for start in week_starts[KNOWN_WEEKS:]:
            in_week = (known["category"] == category) & (known["currency"] == currency) \
                & (known["date"] >= start) & (known["date"] < start + WEEK)
            already = known.loc[in_week, "amount"].sum()
            if abs(weekly) > abs(already):
                rows.append({"date": start, "category": category, "counterparty": "Run rate (not yet invoiced)",
                             "currency": currency, "amount": round(weekly - already, 2), "source": "Run rate"})
    return pd.DataFrame(rows)


def expected_flows(data: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    """All payments we expect from as_of on, in original currency, before any scenario."""
    week_starts = [as_of + i * WEEK for i in range(WEEKS)]
    end = as_of + WEEKS * WEEK
    columns = ["date", "category", "counterparty", "currency", "amount", "source"]
    known = pd.concat([open_items(data, as_of)[columns], recurring_payments(data, as_of, end).reindex(columns=columns)])
    flows = pd.concat([known, run_rate_top_up(data, known, as_of, week_starts).reindex(columns=columns)])
    flows["date"] = pd.to_datetime(flows["date"])  # keeps the date type even when a part is empty
    return flows.reset_index(drop=True)


def apply_scenario(flows: pd.DataFrame, scenario: Scenario) -> pd.DataFrame:
    flows = flows.copy()
    customer_money = (flows["amount"] > 0) & ~flows["category"].isin(RECURRING_CATEGORIES)
    flows.loc[customer_money, "date"] += scenario.delay_days * DAY
    commodity = flows["category"].isin(COMMODITY_CATEGORIES)
    flows.loc[commodity, "amount"] *= 1 + scenario.commodity_shock_pct / 100
    flows["amount_eur"] = to_eur(flows["amount"], flows["currency"], scenario.fx_shock_pct).round(2)
    return flows


def weekly_table(flows: pd.DataFrame, week_starts: list[pd.Timestamp]) -> pd.DataFrame:
    """Sum per category and week. Rows: inflow categories first, then outflows."""
    flows = flows[(flows["date"] >= week_starts[0]) & (flows["date"] < week_starts[-1] + WEEK)]
    if flows.empty:
        return pd.DataFrame(columns=week_starts, dtype=float)
    week = flows["date"].dt.to_period("W-SUN").dt.start_time  # Monday of the payment's week
    table = flows.pivot_table(index="category", columns=week, values="amount_eur", aggfunc="sum", fill_value=0.0)
    table = table.reindex(columns=week_starts, fill_value=0.0)
    totals = table.sum(axis=1)
    order = list(totals[totals >= 0].sort_values(ascending=False).index) + list(totals[totals < 0].sort_values().index)
    return table.loc[order]


def running_balance(table: pd.DataFrame, opening_balance: float) -> pd.DataFrame:
    inflows = table.clip(lower=0).sum()
    outflows = table.clip(upper=0).sum()
    net = inflows + outflows
    closing = opening_balance + net.cumsum()
    return pd.DataFrame({
        "opening": closing - net,
        "inflows": inflows,
        "outflows": outflows,
        "net": net,
        "closing": closing,
    }).round(2)


def build_forecast(data: pd.DataFrame, opening_balance: float, scenario: Scenario = Scenario(),
                   as_of: pd.Timestamp | None = None) -> Forecast:
    as_of = as_of or as_of_date(data)
    week_starts = [as_of + i * WEEK for i in range(WEEKS)]
    flows = apply_scenario(expected_flows(data, as_of), scenario)
    table = weekly_table(flows, week_starts)
    return Forecast(as_of, week_starts, flows, table, running_balance(table, opening_balance))


def actual_history(data: pd.DataFrame, as_of: pd.Timestamp, opening_balance: float, weeks: int = WEEKS) -> pd.DataFrame:
    """Actual weekly cash flows before as_of, and the bank balance calculated backwards from today's balance."""
    starts = [as_of - (weeks - i) * WEEK for i in range(weeks)]
    paid = data[data["paid_date"].notna() & (data["paid_date"] >= starts[0]) & (data["paid_date"] < as_of)]
    net = to_eur(paid["amount"], paid["currency"]).groupby(paid["paid_date"].dt.to_period("W-SUN").dt.start_time).sum()
    net = net.reindex(starts, fill_value=0.0)
    closing = opening_balance - net[::-1].cumsum()[::-1] + net  # balance at the end of each past week
    return pd.DataFrame({"net": net, "closing": closing}).round(2)
