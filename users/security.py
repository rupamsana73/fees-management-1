import hashlib
from django.core.cache import cache
from django.shortcuts import redirect
from django.http import HttpResponse
from django.utils.cache import add_never_cache_headers


def limited(scope, value, limit, seconds):
    key = scope + ":" + hashlib.sha256(value.strip().casefold().encode()).hexdigest()
    if cache.add(key, 1, seconds):
        return False
    try:
        return cache.incr(key) > limit
    except ValueError:
        return False


class AccountGuard:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == 'POST' and request.path in ('/login/', '/admin/login/', '/forgot-password/'):
            reset = request.path == '/forgot-password/'
            identity = request.POST.get('email' if reset else 'username', '')
            ip = request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0] or request.META.get('REMOTE_ADDR', '')
            if limited('ip', ip, 60, 300) or limited('reset' if reset else 'login', identity, 3 if reset else 10, 600):
                return HttpResponse('Too many requests. Try again in 10 minutes.', status=429, headers={'Retry-After': '600'})
        if request.path not in ('/logout/', '/my-profile/change-password/', '/account/password/', '/health/revision/', '/tasks/mail/') and request.user.is_authenticated and request.user.must_change_password:
            return redirect('student-password-change' if request.user.role == 'student' else 'staff-password')
        response = self.get_response(request)
        if request.user.is_authenticated or request.path.startswith(('/reset/', '/forgot-password/', '/login/')):
            add_never_cache_headers(response)
        return response
