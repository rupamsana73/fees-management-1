from django.urls import path

from . import views

urlpatterns = [
    path("months/<int:pk>/prior/", views.prior_dues, name="prior-dues"),
    path("months/<int:pk>/", views.fee_ledger, name="fee-ledger"),
    path("months/<int:pk>/statement.pdf", views.statement_pdf, name="fee-statement"),
    path("months/<int:pk>/<int:payment_id>/unpaid/", views.mark_unpaid, name="mark-unpaid"),
    path("<int:payment_id>/correct/", views.correct_payment, name="correct-payment"),
    path("add/", views.payment_add, name="payment-add"),
    path("reports/", views.reports, name="reports"),
    path("reports/export/csv/", views.reports_csv, name="reports-csv"),
    path("reports/export/excel/", views.reports_excel, name="reports-excel"),
    path("reports/export/pdf/", views.reports_pdf, name="reports-pdf"),
    path("reports/print/", views.reports_print, name="reports-print"),
    path("notifications/", views.notification_history, name="notification-history"),
    path("notifications/<int:pk>/retry/", views.notification_retry, name="notification-retry"),
    path("<int:payment_id>/receipt/", views.payment_receipt, name="payment-receipt"),
    path("<int:payment_id>/receipt/pdf/", views.payment_receipt_pdf, name="payment-receipt-pdf"),
]
