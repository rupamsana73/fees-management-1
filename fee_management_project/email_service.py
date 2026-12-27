import json
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.mail import EmailMultiAlternatives


def _api_enabled():
    return bool(settings.BREVO_API_KEY and settings.BREVO_API_ENABLED)


def _send_via_brevo_api(*, subject, text_content, html_content, from_email, recipients):
    sender = {"email": from_email}
    payload = {
        "sender": sender,
        "to": [{"email": recipient} for recipient in recipients],
        "subject": subject,
        "htmlContent": html_content,
    }
    if text_content:
        payload["textContent"] = text_content

    request = Request(
        settings.BREVO_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "accept": "application/json",
            "api-key": settings.BREVO_API_KEY,
            "content-type": "application/json",
        },
        method="POST",
    )
    with urlopen(request, timeout=10) as response:
        if not 200 <= response.status < 300:
            raise RuntimeError("Brevo API rejected the email.")
    return 1


def send_email(*, subject, text_content, html_content, from_email, recipients):
    if _api_enabled():
        return _send_via_brevo_api(
            subject=subject,
            text_content=text_content,
            html_content=html_content,
            from_email=from_email,
            recipients=recipients,
        )

    if settings.HOSTED_EMAIL:
        raise RuntimeError("Brevo HTTP email is not configured. SMTP is disabled on Render.")

    email = EmailMultiAlternatives(subject, text_content, from_email, recipients)
    email.attach_alternative(html_content, "text/html")
    return email.send(fail_silently=False)
