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
        clock = patch('students.ledger.current_month', return_value=date(2026,12,1))
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.client.force_login(User.objects.create_user(username='tester', role='teacher'))
        self.student, _, _ = create_student_with_account(dict(
            name='Demo Student', email='demo@example.invalid', admission_date=date(2026,1,8), monthly_fee=100))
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
        self.assertEqual(self.pay(year='2027').status_code, 200)
        self.clock.return_value = date(2027,12,1)
        self.assertEqual(self.pay(year='2027').status_code, 302)
        self.assertEqual(FeePayment.objects.count(), 2)

    def test_legacy_does_not_pay_other_months(self):
        FeePayment.objects.create(student=self.student, amount_paid=1200, month='December 2026')
        self.assertContains(self.pay(), 'already paid')
        self.assertFalse(MailJob.objects.exists())
        self.assertEqual(self.pay(month='April').status_code, 302)

    def test_fee_plan(self):
        data = dict(name='Demo', email=self.student.email, course='Math', status='active',
                    monthly_fee='110')
        self.assertTrue(StudentForm(data, instance=self.student).is_valid())
        for fee in ('0', '', '-50'):
            self.assertFalse(StudentForm({**data, 'monthly_fee':fee}, instance=self.student).is_valid())

    def test_rollover_student_permissions_and_correction(self):
        from students.ledger import prepare
        self.clock.return_value = date(2026, 1, 1)
        self.assertEqual(self.student.pending, 100)
        self.clock.return_value = date(2026, 2, 1)
        self.assertEqual(self.student.pending, 200)
        self.assertEqual(self.pay(month='February', ledger=1).status_code, 302)
        p = FeePayment.objects.get()
        self.assertEqual([row['label'] for row in prepare(self.student).unpaid], ['January 2026'])
        page = reverse('fee-ledger', args=[self.student.pk])
        undo = reverse('mark-unpaid', args=[self.student.pk, p.pk])
        self.assertContains(self.client.get(page), 'Mark January 2026 paid')
        teacher = User.objects.get(username='tester')
        student = self.student.user
        student.must_change_password = False
        student.save()
        self.client.force_login(student)
        dashboard = self.client.get(reverse('student-dashboard'))
        self.assertContains(dashboard, 'January 2026')
        self.assertContains(dashboard, p.receipt_number)
        self.assertNotContains(dashboard, 'Mark unpaid')
        self.assertEqual(self.client.post(undo, {'confirm':'yes'}).status_code, 302)
        self.assertEqual(self.client.get(page).status_code, 302)
        self.assertEqual(self.pay(month='January').status_code, 302)
        self.assertEqual(FeePayment.objects.count(), 1)
        pdf = reverse('fee-statement', args=[self.student.pk])
        self.assertTrue(self.client.get(pdf).content.startswith(b'%PDF'))
        self.assertEqual(self.client.get(reverse('fee-statement',args=[self.student.pk+1])).status_code,404)
        self.client.force_login(teacher)
        self.assertEqual(self.client.get(undo).status_code,405)
        self.assertEqual(self.client.post(undo, {'confirm':'yes'}).status_code,302)
        self.assertFalse(FeePayment.objects.exists())
        self.assertEqual(self.student.pending,200)
        self.assertEqual(self.pay(month='February').status_code,302)
        self.assertNotEqual(FeePayment.objects.get().receipt_number,p.receipt_number)

    def test_old_rate_and_year_boundary(self):
        self.clock.return_value = date(2027,1,1)
        self.student.monthly_fee = 140
        self.student.save()
        self.student.monthly_fee = 150
        self.student.save()
        self.assertEqual(self.student.pending, 1350)
        self.assertEqual(self.pay(month='December', amount_paid='150').status_code,200)
        self.assertEqual(self.pay(month='December').status_code,302)
        self.assertEqual(self.pay(month='January',year='2027',amount_paid='150').status_code,302)
        self.assertEqual(self.student.pending,1100)
        self.assertEqual(self.pay(month='February',year='2027').status_code,200)
        self.assertEqual(self.pay(year='2025').status_code,200)

    def prior(self, year, months, amount=80):
        return self.client.post(reverse('prior-dues', args=[self.student.pk]),
                                dict(year=year, months=list(months), amount=amount))

    @patch('payments.notifications.send_email', return_value=1)
    def test_full_year_and_cross_year_collection(self, send):
        self.prior(2024, range(1, 13))
        self.prior(2025, [1], 95)
        page = reverse('fee-ledger', args=[self.student.pk])
        self.assertContains(self.client.get(page), '2024 · 0 paid · 12 unpaid · ₹960.00')
        self.assertEqual(self.pay(year=2024, month='August', extra_month=[
            '2024-09','2024-10','2024-11','2024-12','2025-01'], amount_paid=495).status_code, 302)
        self.assertEqual(FeePayment.objects.count(), 6)
        self.assertEqual(MailJob.objects.count(), 1)
        process_one()
        self.assertIn('January 2025', send.call_args.kwargs['text_content'])
        self.assertIn('August 2024', send.call_args.kwargs['text_content'])
        summary = '2024 · 5 paid · 7 unpaid · ₹560.00'
        self.assertContains(self.client.get(page), summary)
        user = self.student.user
        user.must_change_password = False
        user.save()
        self.client.force_login(user)
        response = self.client.get(reverse('student-dashboard'))
        self.assertContains(response, summary)
        self.assertNotContains(response, 'Add earlier unpaid months')
        self.prior(2025, [2])
        self.assertEqual(self.student.prior_dues.count(), 13)

    def test_earlier_receipt_and_correction(self):
        self.assertEqual(self.pay(year=2020, confirm_history='yes').status_code, 302)
        self.assertEqual(self.student.pending, 1200)
        p = FeePayment.objects.get()
        self.client.post(reverse('mark-unpaid', args=[self.student.pk, p.pk]), {'confirm':'yes'})
        self.assertEqual(self.student.pending, 1300)
        self.assertEqual(self.pay(year=2020).status_code, 302)

    def test_reject_batch_as_a_unit(self):
        self.pay()
        for extra in ['2026-12','2026-01','2027-01','invalid']:
            self.assertEqual(self.pay(month='January', extra_month=[extra], amount_paid=200).status_code, 200)
        self.assertEqual(FeePayment.objects.count(), 1)
        self.assertEqual(MailJob.objects.count(), 1)

    def test_class_income_by_receipt_month(self):
        self.student.course = 'MCA'
        self.student.save()
        self.prior(2024, [1, 2])
        self.pay(year=2024, month='January', extra_month=['2024-02'], amount_paid=160)
        FeePayment.objects.update(payment_date=date(2025, 4, 9))
        self.student.course = 'Other'
        self.student.save()
        url = reverse('admin-dashboard')
        response = self.client.get(url, {'income_month':'2025-04'})
        self.assertEqual(response.context['income_total'], 160)
        group = response.context['income_classes'][0]
        self.assertEqual(group['name'], 'MCA')
        self.assertEqual(group['periods'], {'January 2024':80,'February 2024':80})
        self.assertEqual(self.client.get(url, {'income_month':'2024-01'}).context['income_total'], 0)
        p = FeePayment.objects.first()
        self.client.post(reverse('mark-unpaid', args=[self.student.pk, p.pk]), {'confirm':'yes'})
        self.assertEqual(self.client.get(url, {'income_month':'2025-04'}).context['income_total'], 80)

    def test_advance_through_2040_does_not_create_debt(self):
        data = dict(year=2040, month='December', confirm_advance='yes')
        self.assertContains(self.client.get(self.url), 'value="2040"')
        self.assertEqual(self.pay(**data).status_code, 302)
        self.assertContains(self.pay(**data), 'already paid')
        self.assertEqual(self.pay(year=2041, confirm_advance='yes').status_code, 200)
        self.assertEqual(self.pay(extra_month=['2041-01'], amount_paid=200, confirm_advance='yes').status_code, 200)
        page = self.client.get(reverse('fee-ledger', args=[self.student.pk]))
        self.assertContains(page, 'Paid in advance')
        self.assertEqual(len(page.context['student'].rows), 13)
        self.assertEqual(self.student.pending, 1200)
        p = FeePayment.objects.get()
        self.client.post(reverse('mark-unpaid', args=[self.student.pk, p.pk]), {'confirm':'yes'})
        self.assertEqual(self.student.pending, 1200)
        self.assertNotContains(self.client.get(reverse('fee-ledger', args=[self.student.pk])), 'Paid in advance')

    def test_advance_rollover_and_student_view(self):
        self.assertEqual(self.pay(year=2027, month='January', confirm_advance='yes',
                                  extra_month=['2027-02'], amount_paid=200).status_code, 302)
        self.clock.return_value = date(2027,3,1)
        self.student.monthly_fee = 150
        self.student.save()
        self.assertEqual(self.student.pending, 1350)
        user = self.student.user
        user.must_change_password = False
        user.save()
        self.client.force_login(user)
        page = self.client.get(reverse('student-dashboard'))
        self.assertContains(page, '13 months pending · 1 year + 1 month of fees')
        self.assertContains(page, 'Previous years · 12 unpaid')
        self.assertContains(page, 'This year through now · 1 unpaid')
        self.assertContains(page, '2027 · 2 paid · 1 unpaid')
        self.assertNotContains(page, 'Mark unpaid')
        self.pay(year=2030, confirm_advance='yes', amount_paid=150)
        self.assertEqual(FeePayment.objects.count(), 2)

    def test_failed_reference_preserves_past_months(self):
        self.pay(transaction_id='abc')
        self.prior(2025, [4,5])
        data = dict(month='April', year=2025, extra_month=['2025-05'], amount_paid=160)
        response = self.pay(**data, transaction_id='abc')
        self.assertContains(response, 'Transaction id · This transaction ID has already been recorded.')
        self.assertEqual(response.context['retry_months'], ['2025-05'])
        self.assertContains(response, 'value="April" selected')
        self.assertEqual(self.pay(**data, transaction_id='xyz').status_code, 302)
        self.assertEqual(FeePayment.objects.count(), 3)


@override_settings(HOSTED_EMAIL=True, BREVO_API_ENABLED=True, BREVO_API_KEY='mock')
class CorrectionTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user(username='teacher1', role='teacher'))
        self.a, self.b = [create_student_with_account(dict(name=name, email=name+'@example.invalid',
            admission_date=date(2024,1,1), monthly_fee=100))[0] for name in ('Alpha','Beta')]
        self.old = FeePayment.objects.create(student=self.a, month='January 2024', fee_period=date(2024,1,1),
            payment_date=date(2024,2,10), amount_paid=100, transaction_id="REF1", remarks='Alpha')
        self.url = reverse('correct-payment', args=[self.old.pk])
        self.undo = reverse('mark-unpaid', args=[self.a.pk, self.old.pk])

    def correct(self, **changes):
        data = dict(student=self.b.pk, year=2024, month='January', amount_paid='100', payment_method='Cash',
                    transaction_id='REF1', remarks='Alpha', confirm='yes')
        return self.client.post(self.url, {**data, **changes})

    @patch('payments.notifications.send_email', return_value=1)
    def test_transfer_and_privacy(self, send):
        self.assertContains(self.client.get(self.url), 'Correct payment')
        self.assertEqual(self.correct().status_code,302)
        new = FeePayment.objects.get()
        self.assertEqual(new.student, self.b)
        self.assertEqual(new.replaces, self.old)
        self.assertEqual(new.payment_date, self.old.payment_date)
        self.assertEqual(new.transaction_id, 'REF1')
        self.assertEqual(new.remarks, '')
        self.assertEqual(self.a.pending, self.b.pending + 100)
        self.assertEqual(self.correct().status_code,404)
        self.assertEqual(MailJob.objects.count(),2)
        process_one()
        process_one()
        payloads = {c.kwargs['recipients'][0]:c.kwargs['text_content'] for c in send.call_args_list}
        self.assertIn(self.old.receipt_number, payloads[self.a.email])
        self.assertNotIn('Beta',payloads[self.a.email])
        self.assertNotIn(new.receipt_number,payloads[self.a.email])
        self.assertIn(new.receipt_number,payloads[self.b.email])
        self.assertNotIn('Alpha',payloads[self.b.email])

    @patch('payments.notifications.send_email', return_value=1)
    def test_edit_and_undo(self, send):
        self.assertEqual(self.correct(student=self.a.pk, month='March').status_code,302)
        new = FeePayment.objects.get()
        process_one()
        self.assertIn(new.receipt_number, send.call_args.kwargs['html_content'])
        self.assertIn(self.old.receipt_number, send.call_args.kwargs['html_content'])
        self.client.post(reverse('mark-unpaid',args=[self.a.pk,new.pk]),{'confirm':'yes'})
        process_one()
        self.assertEqual(send.call_count,2)
        self.assertIn('cancelled', send.call_args.kwargs['text_content'])
        self.assertFalse(FeePayment.objects.exists())

    def test_rejected_correction_keeps_payment(self):
        self.assertEqual(self.correct(amount_paid=99).status_code,200)
        self.assertEqual(self.correct(confirm='').status_code,400)
        FeePayment.objects.create(student=self.b, month='January 2024', fee_period=date(2024,1,1),amount_paid=100)
        self.assertContains(self.correct(),'already paid')
        user = self.a.user
        user.must_change_password = False
        user.save()
        self.client.force_login(user)
        self.assertEqual(self.correct(month='March').status_code,302)
        self.assertEqual(self.client.post(self.undo,{'confirm':'yes'}).status_code,302)
        self.assertEqual(FeePayment.objects.get(pk=self.old.pk).transaction_id,'REF1')
        self.assertFalse(MailJob.objects.exists())
