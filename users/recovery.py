from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm, PasswordResetForm
from django.contrib.auth.views import PasswordResetConfirmView, PasswordChangeView
from django.shortcuts import render
from django.urls import reverse_lazy
from django.views.decorators.cache import never_cache
from fee_management_project.email_service import _api_enabled
from .mailqueue import queue_link


class ClearFlag:
    def save(self, commit=True):
        self.user.must_change_password = False
        return super().save(commit)


class SetNew(ClearFlag, SetPasswordForm):
    pass


class Change(ClearFlag, PasswordChangeForm):
    pass


class Confirm(PasswordResetConfirmView):
    form_class = SetNew
    template_name = "users/recovery.html"
    extra_context = {"heading": "Choose a new password"}
    success_url = reverse_lazy("login")


class StaffChange(PasswordChangeView):
    form_class = Change
    template_name = "users/recovery.html"
    extra_context = {"heading": "Change your password"}
    success_url = reverse_lazy("home")


@never_cache
def forgot(request):
    form = PasswordResetForm(request.POST or None)
    available = _api_enabled()
    if request.method == 'POST' and form.is_valid() and available:
        matches = list(form.get_users(form.cleaned_data["email"]))
        if len(matches) == 1:
            queue_link(matches[0], 'reset')
        return render(request, 'users/recovery.html', {'heading': 'Check your email', 'notice': 'If this address is eligible, a single-use link will arrive shortly. It expires in 30 minutes.'})
    return render(request, 'users/recovery.html', {'heading': 'Forgot password?', 'form': form if available else None, 'notice': '' if available else 'Email recovery is not configured yet. Please contact your administrator.'})
