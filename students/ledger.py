"""Calendar months are local to the institute, independent of the receipt date."""
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

ZERO = Decimal("0.00")


def local_today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def current_month():
    return local_today().replace(day=1)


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
    rates = list(student.rates.all())
    rows = []
    for period in months(billing_start(student), current_month()):
        label = period.strftime("%B %Y")
        payment = by_date.get(period) or by_month.get(label.casefold())
        # Each rate change stores the previous rate, valid up to its effective month.
        fee = next((r.previous for r in rates if period < r.effective), student.monthly_fee)
        rows.append(dict(period=period, label=label, payment=payment,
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
    student.overdue = [r for r in student.unpaid if r["period"] < today]
    return student


def accounts(qs):
    return [prepare(s) for s in qs.select_related("user").prefetch_related("payments", "rates")]
