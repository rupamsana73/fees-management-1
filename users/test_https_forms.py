from django.core.cache import cache
from django.test import Client, TestCase, override_settings

from students.utils import create_student_with_account
from .models import MailJob, User


@override_settings(HOSTED_EMAIL=True, BREVO_API_ENABLED=True, BREVO_API_KEY="mock")
class SecureFormTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.addCleanup(cache.clear)
        self.teacher = User.objects.create_user(username='qa_staff', role='teacher',
                                                password='Sample-qa-527!')

    def submit(self, page, target, **fields):
        response = self.client.get(page, secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Referrer-Policy'], 'same-origin')
        self.assertContains(response, 'csrfmiddlewaretoken')
        fields['csrfmiddlewaretoken'] = self.client.cookies['csrftoken'].value
        return self.client.post(target, fields, secure=True, HTTP_REFERER='https://testserver' + page)

    def test_teacher_and_student_sessions(self):
        student, username, password = create_student_with_account(
            dict(name='QA', email='session@example.invalid', total_fee=100))
        student.user.must_change_password = False
        student.user.save()
        for role, name, secret, dashboard in [
            ('teacher', self.teacher.username, 'Sample-qa-527!', '/admin-dashboard/'),
            ('student', username, password, '/student-dashboard/'),
        ]:
            login = self.submit('/login/?role=' + role, '/login/', role=role,
                                username=name, password=secret)
            self.assertEqual(login.url, dashboard)
            self.assertEqual(self.client.post('/logout/', secure=True).status_code, 403)
            self.assertIn('_auth_user_id', self.client.session)
            self.assertEqual(self.submit(dashboard, '/logout/').url, '/login/')
            self.assertNotIn('_auth_user_id', self.client.session)
            self.assertEqual(self.client.get(dashboard, secure=True).status_code, 302)

    def test_student_welcome_and_recovery(self):
        self.client.force_login(self.teacher)
        email = 'welcome@example.invalid'
        added = self.submit('/students/add/', '/students/add/', name='QA Student', email=email,
                            course='Math', total_fee='500', monthly_fee='100', admission_date='2026-01-01', status='active')
        self.assertEqual(added.url, '/students/')
        self.assertTrue(MailJob.objects.filter(kind='welcome', user__email=email).exists())
        self.client.logout()
        response = self.submit('/forgot-password/', '/forgot-password/', email=email)
        self.assertContains(response, 'Check your email')
        self.assertTrue(MailJob.objects.filter(kind='reset', user__email=email).exists())
