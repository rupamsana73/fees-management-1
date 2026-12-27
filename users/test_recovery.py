from unittest.mock import patch
from django.test import TestCase, override_settings
from django.core.cache import cache
from django.urls import reverse
from .models import User, MailJob
from .mailqueue import process_one


@override_settings(HOSTED_EMAIL=True, BREVO_API_KEY="mock", BREVO_API_ENABLED=True)
class RecoveryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(username="quality", role="teacher", email="test@example.invalid", password="Initial-test-848!")

    @patch("users.mailqueue.send_email", return_value=1)
    def test_reset(self, send):
        for email in ("unknown@example.invalid", self.user.email):
            response = self.client.post('/forgot-password/', {"email": email})
            self.assertContains(response, "Check your email")
        self.assertEqual(MailJob.objects.count(), 1)
        process_one()
        path = '/reset/' + send.call_args.kwargs["text_content"].split('/reset/')[1]
        response = self.client.get(path, follow=True)
        self.assertContains(response, 'new_password1')
        password = 'Corrected-test-928!'
        self.client.post(response.redirect_chain[-1][0], {"new_password1":password,"new_password2":password})
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(password))
        self.assertContains(self.client.get(path, follow=True), 'invalid or expired')

    def test_throttle(self):
        for _ in range(11):
            result = self.client.post('/login/', {"role":"teacher","username":"no-user","password":"invalid"})
        self.assertEqual(result.status_code,429)

    def test_teacher_change(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get('/account/password/'),'old_password')

    def test_queue(self):
        from payments.notifications import send_payment_confirmation, send_fee_reminder
        from payments.models import FeePayment, Notification
        from students.utils import create_student_with_account
        st,_,_=create_student_with_account(dict(name="Test",email="st@example.invalid",monthly_fee=100,admission_date="2026-01-01"))
        payment=FeePayment.objects.create(student=st,amount_paid=100,month="April")
        st.refresh_from_db()
        self.assertEqual(send_payment_confirmation(payment).status,"QUEUED")
        self.assertEqual(send_fee_reminder(st).status,"QUEUED")
        with patch('payments.notifications.send_email', return_value=1) as send:
            process_one()
            process_one()
            self.assertEqual(send.call_count,2)
        self.assertEqual(Notification.objects.filter(status="SENT").count(),2)
