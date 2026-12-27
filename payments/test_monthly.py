from datetime import date
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from students.forms import StudentForm
from students.utils import create_student_with_account
from users.mailqueue import process_one
from users.models import User, MailJob
from .models import FeePayment


@override_settings(HOSTED_EMAIL=True, BREVO_API_ENABLED=True, BREVO_API_KEY='mock')
class MonthlyPaymentTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user(username='tester', role='teacher'))
        self.student, _, _ = create_student_with_account(dict(
            name='Demo Student', email='demo@example.invalid', total_fee=1200, monthly_fee=100))
        self.url = reverse('payment-add')

    def pay(self, **changes):
        data = dict(student=self.student.pk, amount_paid='100', month='December', year='2026')
        return self.client.post(self.url, {**data, **changes})

    def test_options_and_auto_fee(self):
        response = self.client.get(self.url, {'student': self.student.pk})
        self.assertContains(response, 'data-fee="100.00"')
        self.assertContains(response, '<select name="month"')
        self.assertContains(response, '<select name="year"')
        self.assertContains(response, self.student.student_id)

    def test_monthly_only(self):
        for data in [dict(amount_paid='99'), dict(amount_paid='1200'), dict(year=''),
                     dict(month='Annual'), dict(month='January 2026')]:
            self.assertEqual(self.pay(**data).status_code, 200)
        self.assertFalse(FeePayment.objects.exists())
        self.assertFalse(MailJob.objects.exists())

    @patch('payments.notifications.send_email', return_value=1)
    def test_one_receipt_one_email_per_period(self, send):
        self.assertEqual(self.pay().status_code, 302)
        self.assertContains(self.pay(), 'already paid')
        self.assertEqual(MailJob.objects.count(), 1)
        process_one()
        self.assertIn('December 2026', send.call_args.kwargs['html_content'])
        self.assertIn('December 2026', send.call_args.kwargs['text_content'])
        payment = FeePayment.objects.get()
        self.assertEqual(payment.fee_period, date(2026, 12, 1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            FeePayment.objects.create(student=self.student, amount_paid=100, month='December 2026',
                                      fee_period=payment.fee_period)
        self.assertEqual(self.pay(year='2027').status_code, 302)
        self.assertEqual(FeePayment.objects.count(), 2)

    def test_legacy_and_exhausted(self):
        FeePayment.objects.create(student=self.student, amount_paid=1200, month='December 2026')
        self.assertContains(self.pay(), 'already paid')
        self.assertContains(self.pay(month='April'), 'outstanding balance')
        self.assertFalse(MailJob.objects.exists())

    def test_fee_plan(self):
        data = dict(name='Demo', email=self.student.email, course='Math', status='active',
                    total_fee='1200', monthly_fee='100')
        self.assertTrue(StudentForm(data, instance=self.student).is_valid())
        for fee in ('0', '', '110', '-50'):
            self.assertFalse(StudentForm({**data, 'monthly_fee':fee}, instance=self.student).is_valid())
