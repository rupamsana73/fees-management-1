from users.mailqueue import queue_link
from django.views.decorators.cache import never_cache
from fee_management_project.email_service import _api_enabled
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import DecimalField, ExpressionWrapper, F, Prefetch, Sum, Value
from django.db.models.functions import Coalesce
from decimal import Decimal
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST
import logging

from users.models import User
from users.audit import record_audit
from users.models import AuditLog
from payments.models import Notification
from payments.notifications import NoPendingFeeError, ReminderCooldownError, send_fee_reminder
from fee_management_project.email_service import send_email

from .decorators import admin_required
from .forms import AddStudentForm, StudentForm
from .models import Student
from .utils import create_student_with_account, generate_temporary_password


logger = logging.getLogger(__name__)


def _send_credentials_email(request, student, username, password):
    context = {
        "student_name": student.name,
        "student_id": student.student_id,
        "username": username,
        "temporary_password": password,
        "login_url": request.build_absolute_uri("/login/"),
        "client_name": "Debasis Kamila",
    }
    html_content = render_to_string("emails/student_credentials.html", context)
    text_content = render_to_string("emails/student_credentials.txt", context)
    sent_count = send_email(
        subject="FeeFlow - Your Student Account Credentials",
        text_content=text_content,
        html_content=html_content,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipients=[student.email],
    )
    if sent_count != 1:
        raise RuntimeError("The email backend did not accept the credential email.")
    logger.debug("Student credential operation for pk=%s", student.pk)
    return sent_count


@login_required
@admin_required
@never_cache
def student_list(request):
    students = student_balance_queryset()
    if settings.HOSTED_EMAIL:
        from users.models import MailJob
        if MailJob.objects.filter(kind="welcome", state="failed").exists():
            messages.warning(request, "Some setup emails failed. Check the email address and use the envelope to send a new link.")
    credentials = request.session.pop("created_student_credentials", None)
    if settings.HOSTED_EMAIL:
        credentials = None
    return render(
        request,
        "students/student_list.html",
        {
            "students": students,
            "add_form": AddStudentForm(),
            "created_student_credentials": credentials,
            "show_credential_modal": bool(credentials),
            "hosted_email": settings.HOSTED_EMAIL,
        },
    )


def student_balance_queryset():
    return Student.objects.select_related("user").annotate(
        paid_total=Coalesce(
            Sum("payments__amount_paid"),
            Value(Decimal("0.00")),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        )
    ).annotate(
        pending_total=ExpressionWrapper(
            F("total_fee") - F("paid_total"),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        )
    ).order_by("name")


@login_required
@admin_required
def pending_fees(request):
    reminder_history = Notification.objects.filter(
        notification_type=Notification.NotificationType.FEE_REMINDER
    ).order_by("-sent_at")
    students = student_balance_queryset().filter(pending_total__gt=0).order_by("-pending_total").prefetch_related(
        Prefetch("notifications", queryset=reminder_history, to_attr="reminder_history")
    )
    for student in students:
        student.last_reminder = student.reminder_history[0] if student.reminder_history else None
    return render(request, "students/pending_fees.html", {"students": students})


@login_required
@admin_required
@require_POST
def student_send_fee_reminder(request, pk):
    student = get_object_or_404(Student.objects.select_related("user"), pk=pk)
    try:
        notification = send_fee_reminder(student, force=request.POST.get("override") == "1")
    except NoPendingFeeError:
        messages.info(request, "This student has no pending fee, so no reminder was sent.")
    except ReminderCooldownError:
        messages.warning(
            request,
            "A reminder was already sent within the cooldown period. Use resend to override the cooldown.",
        )
    else:
        if notification.status == "QUEUED":
            messages.info(request, "Reminder queued.")
        elif notification.status == Notification.Status.SENT:
            record_audit(request, AuditLog.Action.REMINDER_SENT, target=student, description="Fee reminder sent")
            messages.success(request, "Fee reminder sent successfully.")
        else:
            messages.error(request, "Fee reminder could not be sent. The failure was recorded for retry.")
    return redirect("pending-fees")


@login_required
@admin_required
def student_add(request):
    form = AddStudentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        payload = {
            "name": form.cleaned_data["name"],
            "email": form.cleaned_data["email"],
            "phone": form.cleaned_data.get("phone", ""),
            "course": form.cleaned_data.get("course", ""),
            "monthly_fee": form.cleaned_data["monthly_fee"],
            "total_fee": form.cleaned_data["total_fee"],
            "admission_date": form.cleaned_data.get("admission_date"),
            "status": form.cleaned_data.get("status", Student.Status.ACTIVE),
        }
        created_credentials = None

        try:
            with transaction.atomic():
                student, username, password = create_student_with_account(payload)
                if settings.HOSTED_EMAIL and _api_enabled():
                    queue_link(student.user, "welcome")
                created_credentials = {
                    "pk": student.pk,
                    "student_id": student.student_id,
                    "username": username,
                    "password": password,
                    "email": student.email,
                }
        except Exception:
            messages.error(request, "Student creation failed. Please review the details and try again.")
            students = student_balance_queryset()
            return render(
                request,
                "students/student_list.html",
                {"students": students, "add_form": form, "open_add_modal": True},
            )

        record_audit(request, AuditLog.Action.STUDENT_CREATED, target=student, description="Student record created")
        if settings.HOSTED_EMAIL:
            if _api_enabled():
                messages.success(request, "Student created. Username and password setup link queued.")
                return redirect("student-list")
            return render(request, "students/student_list.html", {
                "students": student_balance_queryset(), "add_form": AddStudentForm(),
                "created_student_credentials": created_credentials, "show_credential_modal": True,
                "hosted_email": True,
            })

        try:
            logger.debug("Student credential operation for pk=%s", student.pk)
            send_count = _send_credentials_email(request, student, username, password)
            logger.debug("Student credential operation for pk=%s", student.pk)
            messages.success(request, "Student created successfully.")
        except Exception:
            logger.debug("Student credential operation for pk=%s", student.pk)
            request.session["created_student_credentials"] = created_credentials
            messages.warning(
                request,
                "Student created successfully, but the login credentials could not be emailed. Please copy/download the credentials and send them manually.",
            )
            return redirect("student-list")

        request.session["created_student_credentials"] = created_credentials
        return redirect("student-list")

    students = student_balance_queryset()
    if request.method == "POST" and form.errors:
        return render(
            request,
            "students/student_list.html",
            {"students": students, "add_form": form, "open_add_modal": True},
        )
    return render(
        request,
        "students/student_list.html",
        {"students": students, "add_form": form, "open_add_modal": True},
    )


@login_required
@admin_required
@require_POST
def student_resend_credentials(request, pk):
    student = get_object_or_404(Student.objects.select_related("user"), pk=pk)
    logger.debug("Student credential operation for pk=%s", student.pk)
    if settings.HOSTED_EMAIL and not _api_enabled():
        messages.warning(request, "Email is unavailable. The password was not changed.")
        return redirect("student-list")
    if settings.HOSTED_EMAIL:
        from users.security import limited
        if limited("invite", str(student.pk), 3, 600):
            messages.warning(request, "Please wait before sending another link.")
        elif student.email and student.email.casefold() == student.user.email.casefold():
            queue_link(student.user, "welcome")
            messages.success(request, "Setup link queued. The current password still works.")
            record_audit(request, AuditLog.Action.CREDENTIALS_RESENT, target=student, description="Setup link queued")
        else:
            messages.error(request, "Check the student email before sending.")
        return redirect("student-list")
    password = generate_temporary_password(student.name, student.student_id)

    with transaction.atomic():
        student.user.must_change_password = True
        student.user.set_password(password)
        student.user.save(update_fields=["password", "must_change_password"])

    credentials = {
        "pk": student.pk,
        "student_id": student.student_id,
        "username": student.user.username,
        "password": password,
        "email": student.email,
    }
    try:
        logger.debug("Student credential operation for pk=%s", student.pk)
        send_count = _send_credentials_email(request, student, student.user.username, password)
        logger.debug("Student credential operation for pk=%s", student.pk)
    except Exception:
        logger.debug("Student credential operation for pk=%s", student.pk)
        request.session["created_student_credentials"] = credentials
        messages.warning(
            request,
            "Email delivery failed. The new password was saved; please check the Brevo SMTP configuration and retry.",
        )
    else:
        request.session["created_student_credentials"] = credentials
        messages.success(request, "A new temporary password was emailed successfully.")

    record_audit(request, AuditLog.Action.CREDENTIALS_RESENT, target=student, description="Student credentials resend requested")

    return redirect("student-list")


@login_required
@admin_required
def student_edit(request, pk):
    student = get_object_or_404(Student, pk=pk)
    old_status = student.status
    form = StudentForm(request.POST or None, instance=student)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
            student.user.email = student.email
            student.user.save(update_fields=["email"])
        record_audit(request, AuditLog.Action.STUDENT_UPDATED, target=student, description="Student record updated")
        if old_status != student.status:
            record_audit(request, AuditLog.Action.STUDENT_STATUS_CHANGED, target=student, description="Student status changed")
        messages.success(request, "Student updated successfully.")
        return redirect("student-list")

    return render(request, "students/student_form.html", {"form": form, "title": "Edit Student"})


@login_required
@admin_required
@require_POST
def student_delete(request, pk):
    student = get_object_or_404(Student, pk=pk)
    student.user.delete()
    messages.success(request, "Student deleted successfully.")
    return redirect("student-list")


