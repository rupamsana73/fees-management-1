"""Calendar months are local to the institute, independent of the receipt date."""
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

ZERO = Decimal("0.00")


def local_today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def current_month():
    return local_today().replace(day=1)


def last_payment_year():
    return max(2040, current_month().year)


def months(start, end):
    while start <= end:
        yield start
        start = date(start.year + (start.month == 12), start.month % 12 + 1, 1)


def billing_start(student):
    return (student.admission_date or student.user.date_joined.date()).replace(day=1)


def ledger(student):
    payments = list(student.payments.all())
    by_month = {p.month.casefold(): p for p in payments if not p.fee_period}
    by_date = {p.fee_period: p for p in payments if p.fee_period}
    # Recognize only unambiguous legacy month + year receipts.
    for label, receipt in by_month.items():
        try:
            period = datetime.strptime(label, "%B %Y").date()
        except ValueError:
            continue
        if period.strftime("%B %Y").casefold() == label:
            by_date.setdefault(period, receipt)
    rates = list(student.rates.all())
    rows = []
    first, last = billing_start(student), current_month()
    # Historical receipts must not invent debt for the intervening years.
    manual = {r.period: r.amount for r in student.prior_dues.all()}
    prior = sorted(d for d in set(by_date) | set(manual) if d < first and d <= last)
    # Only actual receipts appear after this month. Future gaps are never dues.
    advances = sorted(d for d in by_date if d > last)
    for period in [*prior, *months(first, last), *advances]:
        label = period.strftime("%B %Y")
        payment = by_date.get(period) or by_month.get(label.casefold())
        # Each rate change stores the previous rate, valid up to its effective month.
        fee = next((r.previous for r in rates if period < r.effective), student.monthly_fee)
        fee = manual.get(period, fee)
        rows.append(dict(period=period, label=label, payment=payment, advance=period > last, manual=period in manual and period < first,
                         amount=payment.amount_paid if payment else fee))
    return rows


def prepare(student):
    student.rows = ledger(student)
    student.unpaid = [r for r in student.rows if not r["payment"]]
    student.paid_total = sum((p.amount_paid for p in student.payments.all()), ZERO)
    student.pending_total = sum((r["amount"] or ZERO for r in student.unpaid), ZERO)
    student.billed = student.paid_total + student.pending_total
    student.paid_count = len(student.rows) - len(student.unpaid)
    today = current_month()
    student.previous_due_count = sum(r["period"].year < today.year for r in student.unpaid)
    student.this_year_due_count = len(student.unpaid) - student.previous_due_count
    student.due_years, student.due_months = divmod(len(student.unpaid), 12)
    student.overdue = [r for r in student.unpaid if r["period"] < today]
    years = {}
    student.current_row = None
    for row in student.rows:
        if row["period"] == today:
            student.current_row = row
        year = row["period"].year
        group = years.setdefault(year, dict(year=year, rows=[], unpaid=0, paid=0, due=ZERO))
        group["rows"].append(row)
        if row["payment"]:
            group["paid"] += 1
        else:
            group["unpaid"] += 1
            group["due"] += row["amount"] or ZERO
    student.year_groups = list(reversed(years.values()))
    return student


def accounts(qs):
    return [prepare(s) for s in qs.select_related("user").prefetch_related("payments", "rates", "prior_dues")]
