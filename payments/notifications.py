import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from fee_management_project.email_service import _api_enabled
from django.template.loader import render_to_string
from django.utils import timezone

from fee_management_project.email_service import send_email

from .models import FeePayment, Notification


logger = logging.getLogger(__name__)


class ReminderCooldownError(Exception):
    def __init__(self, notification):
        self.notification = notification
        super().__init__("A fee reminder was already sent during the cooldown period.")


class NoPendingFeeError(Exception):
    pass


def _safe_error_message(error):
    return f"{type(error).__name__}: email delivery failed"


@transaction.atomic
def _send_notification(*, student, notification_type, subject, context, related_payment=None, existing=None):
    if existing is None and settings.HOSTED_EMAIL:
        from users.mailqueue import MailJob, wake
        type(student).objects.select_for_update().get(pk=student.pk)
        pending = Notification.objects.filter(student=student, related_payment=related_payment,
            notification_type=notification_type, status="QUEUED").first()
        if pending:
            return pending
        note = Notification.objects.create(student=student, notification_type=notification_type,
            recipient_email=student.email, related_payment=related_payment,
            status="QUEUED" if _api_enabled() else "FAILED",
            error_message="" if _api_enabled() else "Email service not configured")
        if note.status == "QUEUED":
            MailJob.objects.create(key=f"note:{note.pk}", user=student.user, notification=note,
                                   kind="payment" if related_payment else "reminder")
            transaction.on_commit(wake.set)
        return note
    notification = existing or Notification.objects.create(
        student=student,
        notification_type=notification_type,
        recipient_email=student.email,
        status=Notification.Status.FAILED,
        related_payment=related_payment,
    )
    try:
        text_content = render_to_string(context["text_template"], context)
        html_content = render_to_string(context["html_template"], context)
        sent_count = send_email(
            subject=subject,
            text_content=text_content,
            html_content=html_content,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipients=[student.email],
        )
        if sent_count != 1:
            raise RuntimeError("Email backend did not accept the message.")
    except Exception as error:
        notification.error_message = _safe_error_message(error)
        notification.save(update_fields=["error_message"])
        logger.warning(
            "FeeFlow notification failed: type=%s student_id=%s error_type=%s",
            notification_type,
            student.student_id,
            type(error).__name__,
        )
        return notification

    notification.status = Notification.Status.SENT
    notification.error_message = ""
    notification.sent_at = timezone.now()
    notification.save(update_fields=["status", "error_message", "sent_at"])
    logger.info(
        "FeeFlow notification sent: type=%s student_id=%s",
        notification_type,
        student.student_id,
    )
    return notification


def send_payment_confirmation(payment, *, existing=None):
    student = payment.student
    lines = list(FeePayment.objects.filter(student=student, batch_id=payment.batch_id).order_by("fee_period")) if payment.batch_id else [payment]
    context = {
        "student_name": student.name,
        "student_id": student.student_id,
        "fee_month": ", ".join(p.month for p in lines),
        "payment_amount": sum(p.amount_paid for p in lines),
        "payment_date": payment.payment_date,
        "payment_method": payment.payment_method or "Cash",
        "receipt_number": ", ".join(p.receipt_number for p in lines),
        "monthly_fee": student.monthly_fee,
        "total_paid": student.paid,
        "pending_amount": payment.remaining_balance,
        "client_name": "Debasis Kamila",
        "text_template": "emails/payment_confirmation.txt",
        "html_template": "emails/payment_confirmation.html",
    }
    return _send_notification(
        existing=existing,
        student=student,
        notification_type=Notification.NotificationType.PAYMENT_CONFIRMATION,
        subject="FeeFlow - Payment Confirmation",
        context=context,
        related_payment=payment,
    )


def send_fee_reminder(student, *, force=False, existing=None):
    from students.ledger import prepare
    pending_amount = prepare(student).pending_total
    if pending_amount <= Decimal("0.00"):
        raise NoPendingFeeError("Student has no pending fee.")

    cooldown_start = timezone.now() - timedelta(days=settings.FEE_REMINDER_COOLDOWN_DAYS)
    latest_sent = student.notifications.filter(
        notification_type=Notification.NotificationType.FEE_REMINDER,
        status=Notification.Status.SENT,
        sent_at__gte=cooldown_start,
    ).first()
    if latest_sent and not force:
        raise ReminderCooldownError(latest_sent)

    context = {
        "student_name": student.name,
        "student_id": student.student_id,
        "monthly_fee": student.monthly_fee,
        "unpaid_months": ", ".join(r["label"] for r in student.unpaid),
        "amount_paid": student.paid,
        "pending_amount": pending_amount,
        "client_name": "Debasis Kamila",
        "text_template": "emails/fee_reminder.txt",
        "html_template": "emails/fee_reminder.html",
    }
    return _send_notification(
        existing=existing,
        student=student,
        notification_type=Notification.NotificationType.FEE_REMINDER,
        subject="FeeFlow - Fee Payment Reminder",
        context=context,
    )


def send_correction(payment, *, existing=None):
    # Never disclose a transfer destination to the original account.
    student = payment.student
    replacement = FeePayment.objects.filter(replaces=payment, student=student).first()
    return _send_notification(
        student=student, related_payment=payment, existing=existing,
        notification_type=Notification.NotificationType.PAYMENT_CORRECTION,
        subject=f"FeeFlow - Payment correction for {payment.month}",
        context={
            "student": student, "old": payment, "replacement": replacement,
            "balance": student.pending,
            "text_template": "emails/correction.txt",
            "html_template": "emails/correction.html",
        },
    )
