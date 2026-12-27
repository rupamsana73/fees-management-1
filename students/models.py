from django.conf import settings
from django.db import models
from .ledger import ledger, local_today, ZERO
from . import ledger as billing
from django.db import transaction

from .utils import generate_unique_student_id


class Student(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        PENDING = "pending", "Pending"
        INACTIVE = "inactive", "Inactive"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_profile",
    )
    student_id = models.CharField(max_length=50, unique=True, blank=True)
    name = models.CharField(max_length=255)
    email = models.EmailField(blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    course = models.CharField(max_length=255, blank=True)
    # Preserve the legacy database column for existing installations.
    total_fee = models.DecimalField(max_digits=12, decimal_places=2, default=0, editable=False)
    monthly_fee = models.DecimalField(max_digits=12, decimal_places=2, null=True)
    admission_date = models.DateField(default=local_today, blank=True, null=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)

    def __str__(self):
        return f"{self.name} ({self.student_id})"

    @transaction.atomic
    def save(self, *args, **kwargs):
        if not self.student_id:
            self.student_id = generate_unique_student_id()
        if self.pk and (not kwargs.get("update_fields") or "monthly_fee" in kwargs["update_fields"]):
            old = Student.objects.select_for_update().get(pk=self.pk)
            if old.monthly_fee and old.monthly_fee != self.monthly_fee:
                self.rates.get_or_create(effective=billing.current_month(), defaults={"previous": old.monthly_fee})
        super().save(*args, **kwargs)

    @property
    def paid(self):
        return sum((p.amount_paid for p in self.payments.all()), ZERO)

    @property
    def pending(self):
        return sum((r["amount"] or ZERO for r in ledger(self) if not r["payment"]), ZERO)


class FeeRateChange(models.Model):
    student = models.ForeignKey(Student, related_name="rates", on_delete=models.CASCADE)
    effective = models.DateField()
    previous = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["effective"]
        constraints = [models.UniqueConstraint(fields=["student", "effective"], name="one_rate_change_per_month")]


class PriorDue(models.Model):
    """An explicitly assigned fee month before regular billing began."""
    student = models.ForeignKey(Student, related_name="prior_dues", on_delete=models.CASCADE)
    period = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "period"], name="unique_prior_due")]
