"""Durable outbox. Never persist a reset token or cleartext password."""
import logging
import os
import secrets
import threading
import uuid
from datetime import timedelta
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.db import connections, transaction
import json
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.encoding import force_bytes
from django.utils.html import format_html
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from fee_management_project.email_service import send_email, _api_enabled
from .models import MailJob

log = logging.getLogger(__name__)
wake = threading.Event()


def fingerprint(user):
    return salted_hmac("mail-link", f"{user.email}:{user.password}:{user.last_login}", algorithm="sha256").hexdigest()


def queue_link(user, kind):
    MailJob.objects.create(key=uuid.uuid4().hex, kind=kind, user=user, fingerprint=fingerprint(user))
    transaction.on_commit(wake.set)


def deliver(job):
    user, note = job.user, job.notification
    if not user.is_active:
        return False
    if job.kind in ("welcome", "reset"):
        if job.fingerprint != fingerprint(user) or timezone.now()-job.created > timedelta(minutes=20):
            return False
        url = settings.PUBLIC_ORIGIN + reverse('password_reset_confirm', args=[
            urlsafe_base64_encode(force_bytes(user.pk)), default_token_generator.make_token(user)])
        subject = "Set up your FeeFlow account" if job.kind == "welcome" else "Reset your FeeFlow password"
        body = format_html('<p>Username: <strong>{}</strong></p><p><a href="{}">Set your password</a></p><p>This link expires in 30 minutes. Ignore it if you did not request access.</p>', user.username, url)
        return send_email(subject=subject, text_content=f"Username: {user.username}\nSet your password within 30 minutes: {url}",
                          html_content=str(body), from_email=settings.DEFAULT_FROM_EMAIL, recipients=[user.email]) == 1
    from payments.notifications import send_fee_reminder, send_payment_confirmation, NoPendingFeeError, ReminderCooldownError
    if not note or note.student.email != note.recipient_email or note.student.user_id != user.pk:
        return False
    if note.status == 'SENT':
        return True
    if note.status == "CANCELLED":
        return False
    if job.kind == "payment" and note.notification_type == "PAYMENT_CORRECTION":
        from payments.notifications import send_correction
        if not note.related_payment_id or not note.related_payment.voided_at or note.related_payment.student_id != note.student_id:
            return False
        send_correction(note.related_payment, existing=note)
    elif job.kind == 'payment' and note.related_payment_id:
        if note.related_payment.voided_at:
            return False
        send_payment_confirmation(note.related_payment, existing=note)
    elif job.kind == "reminder" and note.student.status == "active":
        try:
            send_fee_reminder(note.student, existing=note)
        except (NoPendingFeeError, ReminderCooldownError):
            return False
    else:
        return False
    if note.status != "SENT":
        raise RuntimeError("Delivery failed")
    return True


def process_one():
    now = timezone.now()
    with transaction.atomic():
        job = (MailJob.objects.select_for_update().filter(state__in=['waiting','running'], due__lte=now)
               .order_by('due').first())
        if not job:
            return False
        job.state = 'running'
        job.attempts += 1
        job.due = now + timedelta(minutes=3)
        job.save()
    try:
        job.state = 'sent' if deliver(job) else 'cancelled'
    except Exception as exc:
        log.warning("Mail job %s: %s", job.pk, type(exc).__name__)
        job.state = 'failed' if job.attempts >= 3 else 'waiting'
        job.due = timezone.now() + timedelta(seconds=30 * job.attempts)
    with transaction.atomic():
        job.save(update_fields=['state','due'])
        if job.notification_id and job.state != 'sent':
            from payments.models import Notification
            Notification.objects.filter(pk=job.notification_id).exclude(status="SENT").update(
                status={'waiting':'QUEUED','cancelled':'CANCELLED','failed':'FAILED'}[job.state],
                error_message='Delivery unsuccessful' if job.state == 'failed' else '')
    return True


def worker():
    while True:
        wake.wait(60)
        wake.clear()
        try:
            if _api_enabled():
                for _ in range(30):
                    if not process_one():
                        break
                else:
                    wake.set()
        except Exception as exc:
            log.warning("Mail worker: %s", type(exc).__name__)
        finally:
            connections.close_all()


@csrf_exempt
@require_POST
def scheduled(request):
    secret = os.getenv('FEEFLOW_TASK_SECRET')
    if not secret or not secrets.compare_digest(request.headers.get('Authorization', ''), 'Bearer '+secret):
        return HttpResponse(status=403)
    if not _api_enabled():
        return HttpResponse(status=503)
    if json.loads(request.body or b'{}').get('reminders') and os.getenv('FEEFLOW_REMINDERS') == '1':
        from django.core.management import call_command
        call_command('send_fee_reminders')
    wake.set()
    return HttpResponse(status=202)
