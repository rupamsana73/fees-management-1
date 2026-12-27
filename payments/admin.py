from django.contrib import admin

from .models import FeePayment


@admin.register(FeePayment)
class FeePaymentAdmin(admin.ModelAdmin):
    # Collections must go through the locked monthly payment form and mail queue.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    list_display = ("student", "amount_paid", "payment_date", "month")
    list_filter = ("payment_date", "month")
    search_fields = ("student__name", "student__student_id")
