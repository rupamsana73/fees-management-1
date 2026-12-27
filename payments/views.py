import csv
from datetime import date
from decimal import Decimal
from io import BytesIO

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render, reverse
from django.utils.html import format_html
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from students.decorators import admin_required
from students.models import Student, PriorDue
from students.ledger import billing_start, current_month, ledger
from calendar import month_name
from django import forms
from students.ledger import accounts, prepare, ZERO
from django.views.decorators.http import require_POST
from django.utils import timezone
from . import documents
from users.models import User
from users.audit import record_audit
from users.models import AuditLog

from .forms import FeePaymentForm
from .models import FeePayment, Notification
from .notifications import send_fee_reminder, send_payment_confirmation, send_correction


@login_required
@admin_required
def payment_add(request):
    initial = {"student": request.GET.get("student", "")}
    if request.GET.get("year", "").isdigit() and len(request.GET["year"]) == 4:
        initial["year"] = request.GET["year"]
    form = FeePaymentForm(request.POST if request.method == "POST" else None,
                          initial=initial)
    if request.method == "POST":
        try:
            with transaction.atomic():
                # Lock the student's current fee plan before validating the balance.
                form.fields["student"].queryset = Student.objects.select_for_update()
                if not form.is_valid():
                    return payment_page(request, form)
                receipts = form.save_collection()
                payment = receipts[0]
                for item in receipts:
                    record_audit(request, AuditLog.Action.PAYMENT_CREATED, target=item, description="Payment recorded")
                note = send_payment_confirmation(payment)
        except IntegrityError:
            if FeePayment.objects.filter(student_id=form.instance.student_id, fee_period=form.instance.fee_period).exists():
                form.add_error("month", "This month is already paid. Choose another month.")
            else:
                form.add_error("transaction_id", "This transaction ID has already been recorded.")
        else:
            if note.status == "FAILED":
                messages.warning(request, "Payment saved. Email not sent. Check notification history.")
            if len(receipts) > 1:
                messages.success(request, f"{len(receipts)} months paid. Total ₹{form.cleaned_data['amount_paid']:.2f}.")
                return redirect("fee-ledger", pk=payment.student_id)
            messages.success(
                request,
                format_html(
                    'Payment added successfully. <a href="{}">View Receipt</a> | <a href="{}">Download PDF</a>',
                    reverse("payment-receipt", args=[payment.pk]),
                    reverse("payment-receipt-pdf", args=[payment.pk]),
                ),
            )
            if request.POST.get("ledger"):
                return redirect("fee-ledger", pk=payment.student_id)
            return redirect("student-list")

    return payment_page(request, form)


def payment_page(request, form):
    students = accounts(Student.objects.order_by("name", "student_id"))
    paid_months = {}
    for student in students:
        rates = list(student.rates.all())
        paid_months[student.pk] = {
            "start": billing_start(student).strftime("%Y-%m"),
            "historyFee": rates[0].previous if rates else student.monthly_fee,
            "months": {row["period"].strftime("%Y-%m"): {"amount": row["amount"], "paid": bool(row["payment"])}
                       for row in student.rows},
        }
    return render(request, "payments/payment_form.html", {
        "form": form, "students": students, "paid_months": paid_months,
        "retry_months": request.POST.getlist("extra_month")[:119],
        "today_month": current_month().strftime("%Y-%m"),
    })


@login_required
def payment_receipt(request, payment_id):
    payment = get_object_or_404(FeePayment, pk=payment_id)
    if request.user.role in {User.Role.ADMIN, User.Role.TEACHER}:
        allowed = True
    elif request.user.role == User.Role.STUDENT:
        allowed = payment.student.user_id == request.user.id
    else:
        allowed = False

    if not allowed:
        return HttpResponse("Forbidden", status=403)

    context = build_receipt_context(payment)
    context["student"] = payment.student
    context["base_template"] = "student_base.html" if request.user.role == User.Role.STUDENT else "admin_base.html"
    context["back_url"] = (
        reverse("payment-history") if request.user.role == User.Role.STUDENT else reverse("student-list")
    )
    return render(request, "payments/receipt.html", context)


@login_required
def payment_receipt_pdf(request, payment_id):
    payment = get_object_or_404(FeePayment, pk=payment_id)
    if request.user.role in {User.Role.ADMIN, User.Role.TEACHER}:
        allowed = True
    elif request.user.role == User.Role.STUDENT:
        allowed = payment.student.user_id == request.user.id
    else:
        allowed = False

    if not allowed:
        return HttpResponse("Forbidden", status=403)

    return _export_response(documents.receipt(payment), "application/pdf",
                            f"FeeFlow_Receipt_{payment.receipt_number}.pdf")


@login_required
@admin_required
def fee_ledger(request, pk):
    student = prepare(get_object_or_404(Student, pk=pk))
    first = billing_start(student)
    return render(request, "payments/ledger.html", {
        "student": student, "can_manage": True, "first": first,
        "existing": [r["period"].strftime("%Y-%m") for r in student.rows if r["period"] < first],
        "years": range(min(first.year if first.month > 1 else first.year - 1, current_month().year), 1999, -1),
        "months": list(enumerate(list(month_name)[1:], 1)),
    })


@login_required
@admin_required
@require_POST
@transaction.atomic
def prior_dues(request, pk):
    student = get_object_or_404(Student.objects.select_for_update(), pk=pk)
    try:
        year = int(request.POST.get("year", ""))
        periods = sorted({date(year, int(m), 1) for m in request.POST.getlist("months")})
        if not periods or year < 2000 or periods[-1] >= billing_start(student) or periods[-1] > current_month():
            raise ValueError
        taken = {r["period"] for r in ledger(student) if r["payment"]}
        if taken.intersection(periods):
            raise ValueError
        if request.POST.get("remove") == "yes":
            if len(periods) != 1:
                raise ValueError
            student.prior_dues.filter(period=periods[0]).delete()
            action = "Removed prior due"
        else:
            amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01")).clean(request.POST.get("amount"))
            if student.prior_dues.filter(period__in=periods).exists():
                raise ValueError
            PriorDue.objects.bulk_create([PriorDue(student=student, period=d, amount=amount) for d in periods])
            action = f"Added prior dues at INR {amount} per month"
    except (ValueError, OverflowError, forms.ValidationError):
        messages.error(request, "Choose unrecorded months before admission and a positive fee. No changes saved.")
    else:
        description = action + " · " + ", ".join(d.strftime("%b %Y") for d in periods)
        record_audit(request, AuditLog.Action.STUDENT_UPDATED, target=student, description=description)
        messages.success(request, description)
    return redirect("fee-ledger", pk=pk)


def cancel_receipt(request, student, payment, *, restore_prior=True):
    if restore_prior and payment.fee_period and payment.fee_period < billing_start(student):
        student.prior_dues.get_or_create(period=payment.fee_period, defaults={"amount": payment.amount_paid})
    payment.voided_at = timezone.now()
    payment.archived_reference = payment.transaction_id
    payment.transaction_id = ""
    payment.save(update_fields=["voided_at", "archived_reference", "transaction_id"])
    pending = Notification.objects.filter(related_payment=payment, notification_type="PAYMENT_CONFIRMATION",
                                          status__in=["QUEUED", "FAILED"])
    remaining = FeePayment.objects.filter(student=student, batch_id=payment.batch_id).first() if payment.batch_id else None
    if remaining:
        pending.update(related_payment=remaining)
    else:
        pending.update(status="CANCELLED")
    record_audit(request, AuditLog.Action.PAYMENT_VOIDED, target=payment,
                 description=f"{student.student_id} · {payment.month} · {payment.receipt_number} cancelled")


def email_result(request, *notes):
    if any(note.status == "FAILED" for note in notes):
        messages.warning(request, "Correction saved. Check notification history for failed emails.")


@login_required
@admin_required
@require_POST
@transaction.atomic
def mark_unpaid(request, pk, payment_id):
    student = get_object_or_404(Student.objects.select_for_update(), pk=pk)
    payment = get_object_or_404(FeePayment.objects.select_for_update(), student=student, pk=payment_id)
    if request.POST.get("confirm") != "yes":
        return HttpResponse("Please confirm the correction.", status=400)
    cancel_receipt(request, student, payment)
    email_result(request, send_correction(payment))
    messages.success(request, f"Receipt {payment.receipt_number} cancelled. Check Monthly fees for the updated balance.")
    return redirect("fee-ledger", pk=pk)


@login_required
@admin_required
def correct_payment(request, payment_id):
    old = get_object_or_404(FeePayment.objects.select_related("student"), pk=payment_id)
    period = old.fee_period or next((r["period"] for r in ledger(old.student) if r["payment"] == old), None)
    if not period:
        return HttpResponse("Choose a monthly receipt to correct.", status=400)
    initial = dict(student=old.student_id, year=period.year, month=month_name[period.month],
                   amount_paid=old.amount_paid, payment_method=old.payment_method,
                   transaction_id=old.transaction_id, remarks=old.remarks)
    form = FeePaymentForm(request.POST if request.method == "POST" else None, initial=initial)
    form.fields["amount_paid"].widget.attrs.pop("readonly", None)
    form.fields["amount_paid"].label = "Full fee for the corrected month (₹)"
    if request.method == "POST":
        if request.POST.get("confirm") != "yes" or "extra_month" in request.POST:
            return HttpResponse("Confirm one receipt at a time.", status=400)
        try:
            target_id = int(request.POST.get("student", ""))
            if not 0 < target_id < 2**63:
                raise ValueError
        except ValueError:
            return HttpResponse("Select a student.", status=400)
        try:
            with transaction.atomic():
                # Use a consistent lock order even for simultaneous opposite transfers.
                locked = {s.pk: s for s in Student.objects.select_for_update().filter(
                    pk__in=[old.student_id, target_id]).order_by("pk")}
                source = get_object_or_404(FeePayment.objects.select_for_update(), pk=old.pk)
                moving = source.student_id != target_id
                cancel_receipt(request, locked[source.student_id], source, restore_prior=not moving)
                form.original = source
                if not form.is_valid():
                    transaction.set_rollback(True)
                elif not moving and period == form.lines[0][0] and all(
                        form.cleaned_data[k] == initial[k] for k in ("payment_method", "transaction_id", "remarks", "amount_paid")):
                    form.add_error(None, "Change a payment detail before confirming.")
                    transaction.set_rollback(True)
                else:
                    form.instance.payment_date = source.payment_date
                    form.instance.replaces = source
                    if not moving:
                        form.instance.course_at_payment = source.course_at_payment
                    elif form.instance.remarks == source.remarks:
                        form.instance.remarks = ""
                    corrected = form.save_collection()[0]
                    record_audit(request, AuditLog.Action.PAYMENT_CREATED, target=corrected,
                                 description=f"Replaces {source.receipt_number} with {corrected.receipt_number}")
                    notes = [send_correction(source)]
                    if moving:
                        notes.append(send_payment_confirmation(corrected))
                    email_result(request, *notes)
                    messages.success(request, f"{source.receipt_number} cancelled. {corrected.receipt_number} recorded for {corrected.student}.")
                    return redirect("fee-ledger", pk=target_id)
        except IntegrityError:
            form.add_error(None, "Receipt conflict. Nothing changed. Check the month and transaction ID.")
    return render(request, "payments/correct.html", {"form": form, "old": old})


@login_required
def statement_pdf(request, pk):
    students = Student.objects.all()
    if request.user.role not in (User.Role.ADMIN, User.Role.TEACHER):
        students = students.filter(user=request.user)
    student = prepare(get_object_or_404(students, pk=pk))
    return _export_response(documents.statement(student), "application/pdf",
                            f"FeeFlow_Statement_{student.student_id}.pdf")


def build_receipt_context(payment):
    previous_paid = payment.previous_paid
    total_paid_after = payment.total_paid_after_payment
    pending = payment.remaining_balance
    return {
        "payment": payment,
        "receipt_number": payment.receipt_number,
        "previous_paid": previous_paid,
        "current_payment": payment.amount_paid,
        "total_paid_after_payment": total_paid_after,
        "pending": pending,
        "payment_status": payment.payment_status,
    }


@login_required
@admin_required
def reports(request):
    context = build_report_context(request)
    return render(
        request,
        "payments/reports.html",
        context,
    )


@login_required
@admin_required
def notification_history(request):
    notifications = Notification.objects.select_related("student", "related_payment")
    student_id = request.GET.get("student")
    notification_type = request.GET.get("notification_type")
    status = request.GET.get("status")
    sent_date = request.GET.get("date")
    if student_id:
        notifications = notifications.filter(student_id=student_id)
    if notification_type:
        notifications = notifications.filter(notification_type=notification_type)
    if status:
        notifications = notifications.filter(status=status)
    if sent_date:
        notifications = notifications.filter(sent_at__date=sent_date)
    return render(
        request,
        "payments/notification_history.html",
        {
            "notifications": notifications,
            "students_for_filter": Student.objects.order_by("name"),
            "selected_student": student_id or "",
            "selected_notification_type": notification_type or "",
            "selected_status": status or "",
            "selected_date": sent_date or "",
            "notification_types": Notification.NotificationType.choices,
            "notification_statuses": Notification.Status.choices,
        },
    )


@login_required
@admin_required
def notification_retry(request, pk):
    if request.method != "POST":
        return redirect("notification-history")
    notification = get_object_or_404(
        Notification.objects.select_related("student", "related_payment"), pk=pk
    )
    if notification.notification_type == Notification.NotificationType.FEE_REMINDER and notification.student.pending <= 0:
        messages.info(request, "No outstanding monthly fees.")
        return redirect("notification-history")
    correction = notification.notification_type == Notification.NotificationType.PAYMENT_CORRECTION
    if not correction and notification.related_payment_id and notification.related_payment.voided_at:
        messages.error(request, "This receipt has been cancelled.")
        return redirect("notification-history")
    if notification.status != Notification.Status.FAILED:
        messages.info(request, "Only failed notifications can be retried.")
        return redirect("notification-history")
    if correction and notification.related_payment_id and notification.related_payment.voided_at:
        retried = send_correction(notification.related_payment)
    elif notification.notification_type == Notification.NotificationType.PAYMENT_CONFIRMATION and notification.related_payment:
        retried = send_payment_confirmation(notification.related_payment)
    elif notification.notification_type == Notification.NotificationType.FEE_REMINDER:
        retried = send_fee_reminder(notification.student, force=True)
    else:
        messages.error(request, "This notification cannot be retried.")
        return redirect("notification-history")
    record_audit(request, AuditLog.Action.NOTIFICATION_RETRIED, target=notification, description="Notification retry requested")
    if retried.status == "QUEUED":
        messages.info(request, "Retry queued.")
    elif retried.status == Notification.Status.SENT:
        messages.success(request, "Notification retry sent successfully.")
    else:
        messages.error(request, "Notification retry failed again. The new failure was recorded.")
    return redirect("notification-history")


def build_report_context(request):
    selected_student_id = request.GET.get("student", "")
    selected_course = request.GET.get("course", "")
    selected_payment_status = request.GET.get("payment_status", "")
    selected_payment_method = request.GET.get("payment_method", "")
    date_from = request.GET.get("date_from", "")
    date_to = request.GET.get("date_to", "")

    filters = Q()
    if selected_student_id:
        filters &= Q(student_id=selected_student_id)
    if selected_course:
        filters &= Q(student__course=selected_course)
    if selected_payment_method:
        filters &= Q(payment_method=selected_payment_method)
    if date_from:
        filters &= Q(payment_date__gte=date_from)
    if date_to:
        filters &= Q(payment_date__lte=date_to)

    payment_list = list(FeePayment.objects.select_related("student").filter(filters).order_by("fee_period", "student__name", "payment_date", "pk"))

    students = Student.objects.filter(
        **({"pk": selected_student_id} if selected_student_id else {}),
        **({"course": selected_course} if selected_course else {}),
    ).order_by("name")
    students = accounts(students)
    if selected_payment_status:
        def balance_status(s):
            if not s.rows:
                return ""
            if not s.unpaid:
                return "PAID"
            return "PARTIAL" if s.paid_count else "PENDING"
        students = [s for s in students if balance_status(s) == selected_payment_status.upper()]
        selected = {s.pk for s in students}
        payment_list = [p for p in payment_list if p.student_id in selected]
    student_rows = [{
        "id": s.pk, "name": s.name, "student_id": s.student_id, "course": s.course,
        "total_fee": s.billed, "paid_total": s.paid_total, "pending_total": s.pending_total,
        "last_payment_date": max((p.payment_date for p in s.payments.all()), default=None),
        "unpaid": ", ".join(r["label"] for r in s.unpaid),
    } for s in students]
    total_fees = sum((s.billed for s in students), ZERO)
    total_collected = sum((p.amount_paid for p in payment_list), ZERO)
    status_rows = [
        {"label": "Paid", "total": sum(s.paid_count for s in students)},
        {"label": "Unpaid", "total": sum(len(s.unpaid) for s in students)},
    ]

    monthly_totals = {}
    course_totals = {}
    method_totals = {}
    for payment in sorted(payment_list, key=lambda p: p.payment_date):
        monthly_totals[payment.payment_date.strftime("%B %Y")] = monthly_totals.get(
            payment.payment_date.strftime("%B %Y"), Decimal("0.00")
        ) + payment.amount_paid
        course = payment.student.course or "Unassigned"
        method = payment.payment_method or "Cash"
        course_totals[course] = course_totals.get(course, Decimal("0.00")) + payment.amount_paid
        method_totals[method] = method_totals.get(method, Decimal("0.00")) + payment.amount_paid

    payment_rows = [{
        "id": payment.pk,
        "receipt_number": payment.receipt_number,
        "fee_month": payment.month,
        "payment_date": payment.payment_date,
        "student_name": payment.student.name,
        "student_id": payment.student.student_id,
        "course": payment.student.course,
        "amount_paid": payment.amount_paid,
        "payment_method": payment.payment_method or "Cash",
        "transaction_id": payment.transaction_id or "",
        "status": payment.payment_status,
        "student_url": reverse("payment-receipt", args=[payment.pk]),
    } for payment in payment_list]

    return {
        "student_rows": student_rows,
        "payment_rows": payment_rows,
        "report_total_students": len(student_rows),
        "report_total_fees": total_fees,
        "report_collected": total_collected,
        "report_pending": sum((s.pending_total for s in students), ZERO),
        "report_fully_paid": sum(bool(s.rows) and not s.unpaid for s in students),
        "report_partially_paid": sum(Decimal("0.00") < row["paid_total"] < row["total_fee"] for row in student_rows),
        "report_unpaid": sum(bool(s.unpaid) and not s.paid_count for s in students),
        "monthly_collections": [{"label": label, "total": total} for label, total in monthly_totals.items()],
        "course_collections": [{"label": label, "total": total} for label, total in sorted(course_totals.items(), key=lambda item: item[1], reverse=True)],
        "method_collections": [{"label": label, "total": total} for label, total in sorted(method_totals.items(), key=lambda item: item[1], reverse=True)],
        "status_rows": status_rows,
        "students_for_dropdown": Student.objects.order_by("name"),
        "course_options": Student.objects.exclude(course="").order_by("course").values_list("course", flat=True).distinct(),
        "payment_method_options": FeePayment.objects.exclude(payment_method="").order_by("payment_method").values_list("payment_method", flat=True).distinct(),
        "selected_student": selected_student_id,
        "selected_course": selected_course,
        "selected_payment_status": selected_payment_status,
        "selected_payment_method": selected_payment_method,
        "date_from": date_from,
        "date_to": date_to,
        "applied_filters": [
            ("Date From", date_from or "All"),
            ("Date To", date_to or "All"),
            ("Student", next((row["name"] for row in student_rows if str(row["id"]) == selected_student_id), "All")),
            ("Course", selected_course or "All"),
            ("Payment Status", selected_payment_status or "All"),
            ("Payment Method", selected_payment_method or "All"),
        ],
    }


def _export_response(content, content_type, filename):
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@login_required
@admin_required
def reports_csv(request):
    context = build_report_context(request)
    rows = context["payment_rows"]
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="FeeFlow_Report.csv"'
    writer = csv.writer(response)
    writer.writerow(["Receipt Number", "Payment Date", "Student Name", "Student ID", "Course", "Amount Paid", "Payment Method", "Transaction Reference", "Status", "Fee Month"])
    for row in rows:
        writer.writerow([row["receipt_number"], row["payment_date"].isoformat(), row["student_name"], row["student_id"], row["course"], f'{row["amount_paid"]:.2f}', row["payment_method"], row["transaction_id"], row["status"], row["fee_month"]])
    return response


@login_required
@admin_required
def reports_excel(request):
    context = build_report_context(request)
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    summary.append(["FeeFlow Financial Report"])
    summary.append(["Generated", date.today()])
    summary.append([])
    summary.append(["Metric", "Value"])
    for label, value in (("Total Students", context["report_total_students"]), ("Fees billed", context["report_total_fees"]), ("Total Collected", context["report_collected"]), ("Total Pending", context["report_pending"]), ("Fully Paid", context["report_fully_paid"]), ("Partially Paid", context["report_partially_paid"]), ("Unpaid", context["report_unpaid"])):
        summary.append([label, value])
    summary.append([])
    summary.append(["Applied Filter", "Value"])
    for label, value in context["applied_filters"]:
        summary.append([label, value])
    _style_sheet(summary, 2, header_rows=(4, 13))

    student_sheet = workbook.create_sheet("Student Fee Report")
    student_sheet.append(["Student", "Student ID", "Course", "Billed", "Collected", "Pending", "Last Payment"])
    for row in context["student_rows"]:
        student_sheet.append([row["name"], row["student_id"], row["course"], row["total_fee"], row["paid_total"], row["pending_total"], row["last_payment_date"]])
    _style_sheet(student_sheet, 7, money_columns=(4, 5, 6), date_columns=(7,))

    payment_sheet = workbook.create_sheet("Payment Report")
    payment_sheet.append(["Receipt Number", "Date", "Student", "Student ID", "Course", "Amount", "Method", "Transaction Reference", "Status", "Fee Month"])
    for row in context["payment_rows"]:
        payment_sheet.append([row["receipt_number"], row["payment_date"], row["student_name"], row["student_id"], row["course"], row["amount_paid"], row["payment_method"], row["transaction_id"], row["status"], row["fee_month"]])
    _style_sheet(payment_sheet, 10, money_columns=(6,), date_columns=(2,))

    for title, rows in (("Course Analytics", context["course_collections"]), ("Payment Method Analytics", context["method_collections"])):
        sheet = workbook.create_sheet(title)
        sheet.append(["Category", "Collected"])
        for row in rows:
            sheet.append([row["label"], row["total"]])
        _style_sheet(sheet, 2, money_columns=(2,))

    output = BytesIO()
    workbook.save(output)
    return _export_response(output.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "FeeFlow_Report.xlsx")


def _style_sheet(sheet, column_count, money_columns=(), date_columns=(), header_rows=(1,)):
    header_fill = PatternFill("solid", fgColor="17324D")
    for row_number in header_rows:
        for cell in sheet[row_number]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center")
    sheet.freeze_panes = "A2" if header_rows == (1,) else "A5"
    for column in money_columns:
        for cell in list(sheet.columns)[column - 1][1:]:
            cell.number_format = '#,##0.00'
    for column in date_columns:
        for cell in list(sheet.columns)[column - 1][1:]:
            cell.number_format = "dd mmm yyyy"
    for index in range(1, column_count + 1):
        sheet.column_dimensions[get_column_letter(index)].width = 20


@login_required
@admin_required
def reports_pdf(request):
    context = build_report_context(request)
    return _export_response(documents.report(context), "application/pdf", "FeeFlow_Report.pdf")


@login_required
@admin_required
def reports_print(request):
    context = build_report_context(request)
    context["print_view"] = True
    context["today"] = date.today()
    return render(request, "payments/reports_print.html", context)
