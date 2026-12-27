from calendar import month_name
import uuid
from datetime import date
from decimal import Decimal
from students import ledger as billing

from django import forms

from students.models import Student

from .models import FeePayment


class FeePaymentForm(forms.ModelForm):
    month = forms.ChoiceField(choices=[(m, m) for m in list(month_name)[1:]],
                              widget=forms.Select(attrs={"class": "form-select"}))
    year = forms.TypedChoiceField(coerce=int, widget=forms.Select(attrs={"class": "form-select"}))

    class Meta:
        model = FeePayment
        fields = (
            "student",
            "year",
            "month",
            "amount_paid",
            "payment_method",
            "transaction_id",
            "remarks",
        )
        widgets = {
            "student": forms.Select(attrs={"class": "form-select"}),
            "amount_paid": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "readonly": True}),

            "payment_method": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "UPI / Cash / Bank Transfer"}
            ),
            "transaction_id": forms.TextInput(attrs={"class": "form-control", "placeholder": "TXN123456"}),
            "remarks": forms.TextInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = billing.current_month()
        self.fields["year"].choices = [(y, y) for y in range(billing.last_payment_year(), 1999, -1)]
        self.initial.setdefault("year", today.year)
        self.initial.setdefault("month", month_name[today.month])
        self.fields["student"].queryset = Student.objects.order_by("name")

    def clean(self):
        data = super().clean()
        student, amount = data.get("student"), data.get("amount_paid")
        if not student or not data.get("year") or not data.get("month"):
            return data
        primary = date(data["year"], list(month_name).index(data["month"]), 1)
        extras = self.data.getlist("extra_month") if hasattr(self.data, "getlist") else self.data.get("extra_month", [])
        if len(extras) > 119:
            self.add_error("month", "Choose at most 120 months per transaction.")
            return data
        try:
            selected = [primary] + [date.fromisoformat(key + "-01") for key in extras]
        except (ValueError, TypeError):
            self.add_error("month", "Invalid month selection.")
            return data
        if len(set(selected)) != len(selected):
            self.add_error("month", "A month was selected twice.")
            return data
        rows = {r["period"]: r for r in billing.ledger(student)}
        self.lines = []
        first = billing.billing_start(student)
        for period in sorted(selected):
            if period.year < 2000 or period.year > billing.last_payment_year():
                self.add_error("month", "Choose a year from the list.")
                return data
            row = rows.get(period)
            original = getattr(self, "original", None)
            if original and original.student_id == student.pk and original.fee_period == period:
                # A change in payment method must not reprice an earlier advance.
                row = {"payment": None, "amount": original.amount_paid}
            if period > billing.current_month() and not row:
                if period < first:
                    self.add_error("month", "Advance payments start from admission.")
                    return data
                if self.data.get("confirm_advance") != "yes":
                    self.add_error("month", "Confirm the advance payment at the current monthly fee.")
                    return data
                row = {"amount": student.monthly_fee, "payment": None}
            if period < first and not row:
                if self.data.get("confirm_history") != "yes":
                    self.add_error("month", "Confirm the selected months before admission.")
                    return data
                rate = next((r.previous for r in student.rates.all() if period < r.effective), student.monthly_fee)
                row = {"amount": rate, "payment": None}
            if not row or not row["amount"]:
                self.add_error("student", "Set a monthly fee in Edit student first.")
                return data
            if row["payment"]:
                self.add_error("month", "This month is already paid. Choose another month.")
                return data
            self.lines.append((period, row["amount"]))
        if amount != sum(value for _, value in self.lines):
            expected = sum(value for _, value in self.lines)
            self.add_error("amount_paid", f"Full monthly fees for this selection total ₹{expected:.2f}. Check the amount received.")
        self.instance.fee_period = self.lines[0][0]
        data["month"] = self.instance.fee_period.strftime("%B %Y")
        return data

    def save_collection(self):
        # The caller holds a student lock through validation and all inserts.
        batch = uuid.uuid4() if len(self.lines) > 1 else None
        records = []
        for index, (period, amount) in enumerate(self.lines):
            if not index:
                self.instance.batch_id = batch
                self.instance.amount_paid = amount
                records.append(self.save())
            else:
                records.append(FeePayment.objects.create(
                    student=self.instance.student, fee_period=period, amount_paid=amount,
                    payment_date=self.instance.payment_date, month=period.strftime("%B %Y"),
                    payment_method=self.instance.payment_method, remarks=self.instance.remarks,
                    batch_id=batch))
        return records

    def clean_amount_paid(self):
        amount_paid = self.cleaned_data["amount_paid"]
        if amount_paid <= Decimal("0.00"):
            raise forms.ValidationError("Payment amount must be greater than zero.")
        return amount_paid

    def clean_transaction_id(self):
        transaction_id = self.cleaned_data["transaction_id"].strip()
        if transaction_id and FeePayment.all_records.filter(transaction_id=transaction_id).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("This transaction ID has already been recorded.")
        return transaction_id
