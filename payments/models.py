from datetime import date
from decimal import Decimal

from django.db import models

from students.models import Student
from students.ledger import local_today


class CurrentPayments(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(voided_at__isnull=True)


class FeePayment(models.Model):
    objects = CurrentPayments()
    all_records = models.Manager()
    voided_at = models.DateTimeField(null=True, editable=False)
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name="payments",
    )
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2)
    payment_date = models.DateField(default=local_today, editable=False)
    course_at_payment = models.CharField(max_length=255, null=True, editable=False)
    replaces = models.OneToOneField("self", related_name="replacement", null=True,
                                   on_delete=models.SET_NULL, editable=False)
    archived_reference = models.CharField(max_length=120, blank=True, default="", editable=False)
    batch_id = models.UUIDField(null=True, db_index=True, editable=False)
    fee_period = models.DateField(null=True, editable=False)  # First day, null for legacy receipts
    month = models.CharField(max_length=50)
    payment_method = models.CharField(max_length=50, blank=True, default="Cash")
    transaction_id = models.CharField(max_length=120, blank=True, default="")
    remarks = models.CharField(max_length=255, blank=True)
    receipt_number = models.CharField(max_length=50, unique=True, blank=True, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("student", "fee_period"), condition=models.Q(voided_at__isnull=True), name="one_active_receipt_per_month"),
            models.UniqueConstraint(
                fields=("transaction_id",),
                condition=~models.Q(transaction_id=""),
                name="unique_nonblank_payment_transaction_id",
            ),
        ]

    def __str__(self):
        return f"{self.student.name} - {self.month} - {self.amount_paid}"

    def save(self, *args, **kwargs):
        if self._state.adding and self.course_at_payment is None:
            self.course_at_payment = self.student.course
        if not self.receipt_number:
            self.receipt_number = self.generate_receipt_number()
        super().save(*args, **kwargs)

    @classmethod
    def generate_receipt_number(cls):
        year = local_today().year
        prefix = f"FF-{year}-"
        latest = (
            cls.all_records.filter(receipt_number__startswith=prefix)
            .order_by("-receipt_number")
            .values_list("receipt_number", flat=True)
            .first()
        )
        next_number = 1
        if latest:
            try:
                next_number = int(latest.split("-")[-1]) + 1
            except ValueError:
                next_number = 1
        return f"{prefix}{next_number:06d}"

    @property
    def previous_paid(self):
        return (
            self.student.payments.filter(
                models.Q(payment_date__lt=self.payment_date)
                | (models.Q(payment_date=self.payment_date) & models.Q(pk__lt=self.pk))
            ).aggregate(total=models.Sum("amount_paid"))["total"]
            or Decimal("0.00")
        )

    @property
    def total_paid_after_payment(self):
        return self.previous_paid + self.amount_paid

    @property
    def remaining_balance(self):
        return self.student.pending

    @property
    def payment_status(self):
        return "VOID" if self.voided_at else "PAID"

    @property
    def formatted_amount(self):
        return f"₹{self.amount_paid:,.2f}"


class Notification(models.Model):
    class NotificationType(models.TextChoices):
        PAYMENT_CONFIRMATION = "PAYMENT_CONFIRMATION", "Payment Confirmation"
        PAYMENT_CORRECTION = "PAYMENT_CORRECTION", "Payment correction"
        FEE_REMINDER = "FEE_REMINDER", "Fee Reminder"

    class Status(models.TextChoices):
        QUEUED = "QUEUED", "Queued"
        CANCELLED = "CANCELLED", "Cancelled"
        SENT = "SENT", "Sent"
        FAILED = "FAILED", "Failed"

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="notifications")
    notification_type = models.CharField(max_length=30, choices=NotificationType.choices)
    recipient_email = models.EmailField()
    sent_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=10, choices=Status.choices)
    related_payment = models.ForeignKey(
        FeePayment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    error_message = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ("-sent_at", "-pk")

    def __str__(self):
        return f"{self.get_notification_type_display()} - {self.student.student_id} - {self.status}"
