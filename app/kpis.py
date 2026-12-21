"""Key figures for the dashboard: liquidity and working capital.

Liquidity
    minimum balance   lowest closing balance in the 13 weeks, and in which week
    headroom          minimum balance + unused credit line: how much cash is really available
Working capital (last 90 days of paid invoices, weighted by amount)
    DSO   days sales outstanding: days from customer invoice to payment
    DPO   days payables outstanding: days from supplier invoice to our payment
    DSO - DPO: how many days we finance our customers ourselves
"""

import pandas as pd

from app.config import RECURRING_CATEGORIES
from app.forecast import to_eur

AGING_BUCKETS = ["Not due", "1-30 days", "31-60 days", "> 60 days"]


def liquidity(balances: pd.DataFrame, credit_line: float, min_cash: float) -> dict:
    closing = balances["closing"]
    low_week = closing.idxmin()
    below = closing[closing < min_cash]
    return {
        "opening_balance": float(balances["opening"].iloc[0]),
        "closing_balance": float(closing.iloc[-1]),
        "min_balance": float(closing.min()),
        "min_week": low_week.strftime("%Y-%m-%d"),
        "headroom": float(closing.min() + credit_line),
        "weeks_below_min_cash": int(len(below)),
        "first_week_below_min_cash": below.index[0].strftime("%Y-%m-%d") if len(below) else None,
        "needs_credit_line": bool(closing.min() < 0),
    }


def _weighted_days(rows: pd.DataFrame, start: str, end: str) -> float | None:
    if rows.empty:
        return None
    days = (rows[end] - rows[start]).dt.days
    weights = to_eur(rows["amount"], rows["currency"]).abs()
    return round(float((days * weights).sum() / weights.sum()), 1)


def working_capital(data: pd.DataFrame, as_of: pd.Timestamp) -> dict:
    recent = data[data["paid_date"].notna() & (data["paid_date"] >= as_of - pd.Timedelta(days=90))
                  & ~data["category"].isin(RECURRING_CATEGORIES)]
    receivables, payables = recent[recent["amount"] > 0], recent[recent["amount"] < 0]
    dso = _weighted_days(receivables, "invoice_date", "paid_date")
    dpo = _weighted_days(payables, "invoice_date", "paid_date")

    open_items = data[data["paid_date"].isna()]
    open_eur = to_eur(open_items["amount"], open_items["currency"])
    overdue = (open_items["due_date"] < as_of) & (open_eur > 0)
    return {
        "dso_days": dso,
        "dpo_days": dpo,
        "cash_gap_days": round(dso - dpo, 1) if dso is not None and dpo is not None else None,
        "avg_customer_delay_days": _weighted_days(receivables, "due_date", "paid_date"),
        "open_receivables": round(float(open_eur[open_eur > 0].sum()), 2),
        "overdue_receivables": round(float(open_eur[overdue].sum()), 2),
        "open_payables": round(float(open_eur[open_eur < 0].sum()), 2),
    }


def receivables_aging(data: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    """Open customer invoices in EUR by customer and how long they are overdue (a pivot table)."""
    items = data[data["paid_date"].isna() & (data["amount"] > 0)].copy()
    if items.empty:
        return pd.DataFrame(columns=AGING_BUCKETS + ["Total"])
    items["eur"] = to_eur(items["amount"], items["currency"])
    overdue_days = (as_of - items["due_date"]).dt.days
    items["bucket"] = pd.cut(overdue_days, bins=[-10_000, 0, 30, 60, 10_000], labels=AGING_BUCKETS)
    table = items.pivot_table(index="counterparty", columns="bucket", values="eur", aggfunc="sum",
                              fill_value=0.0, observed=False)
    table = table.reindex(columns=AGING_BUCKETS, fill_value=0.0)
    table["Total"] = table.sum(axis=1)
    return table.sort_values("Total", ascending=False).round(2)
