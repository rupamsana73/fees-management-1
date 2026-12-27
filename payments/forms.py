from calendar import month_name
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
        self.fields["year"].choices = [(y, y) for y in range(today.year, 1999, -1)]
        self.initial.update(year=today.year, month=month_name[today.month])
        self.fields["student"].queryset = Student.objects.order_by("name")

    def clean(self):
        data = super().clean()
        student, amount = data.get("student"), data.get("amount_paid")
        if not student or not data.get("year") or not data.get("month"):
            return data
        period = date(data["year"], list(month_name).index(data["month"]), 1)
        self.instance.fee_period = period
        data["month"] = period.strftime("%B %Y")
        row = next((r for r in billing.ledger(student) if r["period"] == period), None)
        if not row:
            self.add_error("month", "Select a month from admission through the current month.")
        elif row["payment"]:
            self.add_error("month", "This month is already paid. Choose another month.")
        elif not row["amount"]:
            self.add_error("student", "Set a monthly fee in Edit student first.")
        elif amount is not None and amount != row["amount"]:
            self.add_error("amount_paid", "Pay exactly the fee for this month.")
        return data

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
