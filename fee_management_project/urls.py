from users.mailqueue import scheduled
import os
from django.http import HttpResponse
from django.views.decorators.cache import never_cache
from django.contrib import admin
from django.urls import include, path


@never_cache
def revision(request):
    return HttpResponse(os.environ.get("RENDER_GIT_COMMIT", "local"), content_type="text/plain")


urlpatterns = [
    path("tasks/mail/", scheduled),
    path("health/revision/", revision),
    path("admin/", admin.site.urls),
    path("", include("users.urls")),
    path("students/", include("students.urls")),
    path("payments/", include("payments.urls")),
]

handler404 = "fee_management_project.views.error_404"
handler403 = "fee_management_project.views.error_403"
handler500 = "fee_management_project.views.error_500"
