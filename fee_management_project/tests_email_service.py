import json
from unittest.mock import patch
from urllib.error import URLError

from django.core import mail
from django.test import SimpleTestCase, override_settings

from .email_service import send_email


class EmailServiceTests(SimpleTestCase):
    @override_settings(
        BREVO_API_ENABLED=False,
        BREVO_API_KEY="test-api-key",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_local_mode_uses_django_smtp_backend(self):
        result = send_email(
            subject="Subject",
            text_content="Plain text",
            html_content="<p>HTML</p>",
            from_email="sender@example.com",
            recipients=["student@example.com"],
        )

        self.assertEqual(result, 1)
        self.assertEqual(mail.outbox[0].subject, "Subject")
        self.assertEqual(mail.outbox[0].from_email, "sender@example.com")
        self.assertEqual(mail.outbox[0].to, ["student@example.com"])
        self.assertEqual(mail.outbox[0].body, "Plain text")
        self.assertEqual(mail.outbox[0].alternatives, [("<p>HTML</p>", "text/html")])

    @override_settings(
        BREVO_API_ENABLED=True,
        BREVO_API_KEY="test-api-key",
        BREVO_API_URL="https://api.example.test/v3/smtp/email",
    )
    @patch("fee_management_project.email_service.urlopen")
    def test_api_mode_sends_expected_request(self, urlopen):
        response = urlopen.return_value.__enter__.return_value
        response.status = 201

        result = send_email(
            subject="Subject",
            text_content="Plain text",
            html_content="<p>HTML</p>",
            from_email="sender@example.com",
            recipients=["student@example.com", "second@example.com"],
        )

        self.assertEqual(result, 1)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.example.test/v3/smtp/email")
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.get_header("Api-key"), "test-api-key")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertEqual(
            json.loads(request.data),
            {
                "sender": {"email": "sender@example.com"},
                "to": [
                    {"email": "student@example.com"},
                    {"email": "second@example.com"},
                ],
                "subject": "Subject",
                "htmlContent": "<p>HTML</p>",
                "textContent": "Plain text",
            },
        )
        urlopen.assert_called_once_with(request, timeout=10)

    @override_settings(
        BREVO_API_ENABLED=True,
        BREVO_API_KEY="",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_api_mode_without_key_falls_back_to_smtp(self):
        result = send_email(
            subject="Subject",
            text_content="Plain text",
            html_content="<p>HTML</p>",
            from_email="sender@example.com",
            recipients=["student@example.com"],
        )

        self.assertEqual(result, 1)
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(
        BREVO_API_ENABLED=True,
        BREVO_API_KEY="test-api-key",
    )
    @patch(
        "fee_management_project.email_service.urlopen",
        side_effect=URLError("Brevo unavailable"),
    )
    def test_api_failure_is_raised_to_existing_callers(self, urlopen):
        with self.assertRaises(URLError):
            send_email(
                subject="Subject",
                text_content="Plain text",
                html_content="<p>HTML</p>",
                from_email="sender@example.com",
                recipients=["student@example.com"],
            )

        urlopen.assert_called_once()
