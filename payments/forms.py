from calendar import month_name
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo
from django.db.models import Q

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
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        self.fields["year"].choices = [(y, y) for y in range(today.year + 5, 1999, -1)]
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
        if not student.monthly_fee or student.monthly_fee <= 0:
            self.add_error("student", "Set a monthly fee in Edit student first.")
        elif student.payments.filter(Q(fee_period=period) | Q(month__iexact=data["month"])).exists():
            self.add_error("month", "This month is already paid. Choose another month.")
        elif student.pending < student.monthly_fee:
            self.add_error("student", "Not enough outstanding balance for a full month.")
        elif amount is not None and amount != student.monthly_fee:
            self.add_error("amount_paid", "Pay exactly one full monthly fee. Check the selected student.")
        return data

    def clean_amount_paid(self):
        amount_paid = self.cleaned_data["amount_paid"]
        if amount_paid <= Decimal("0.00"):
            raise forms.ValidationError("Payment amount must be greater than zero.")
        return amount_paid

    def clean_transaction_id(self):
        transaction_id = self.cleaned_data["transaction_id"].strip()
        if transaction_id and FeePayment.objects.filter(transaction_id=transaction_id).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("This transaction ID has already been recorded.")
        return transaction_id
