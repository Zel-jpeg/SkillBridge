import re
from datetime import timedelta
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from .account_credentials import SECRET_MAIL, invite_manual, mail_contents, mail_recipient_is_current
from .models import AccountChallenge, Batch, BatchEnrollment, EmailNotice, ManagementAction, User


@override_settings(ADMIN_RECOVERY_ACCOUNT='admin@dnsc.edu.ph', ADMIN_RECOVERY_EMAIL='private@example.invalid')
class SectionICredentialsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.staff = User.objects.create_user('staff@dnsc.edu.ph', role='instructor', name='Coordinator', is_approved=True)
        self.admin = User.objects.create_user('admin@dnsc.edu.ph', 'Initial!Admin2026', role='admin', name='Admin')
        self.student = User.objects.create_user('student@dnsc.edu.ph', role='student', name='Student', is_approved=True)
        self.batch = Batch.objects.create(name='Cohort', instructor=self.staff)
        self.enrollment = BatchEnrollment.objects.create(student=self.student, batch=self.batch)
        self.password = 'Lantern!Garden42'

    def link(self, notice):
        text, _ = mail_contents(notice)
        url = re.search(r'https?://[^\s]+/account-action#[^\s]+', text).group()
        return {name: values[0] for name, values in parse_qs(urlsplit(url).fragment).items()}

    def login(self, email, password):
        return self.client.post(reverse('login'), {'email': email, 'password': password}, format='json')

    def confirm(self, payload):
        return self.client.post(reverse('account_action'), payload, format='json')

    def test_one_password_endpoint_returns_the_authenticated_role(self):
        for account in (self.staff, self.student):
            account.email = f'{account.role}@example.invalid'
            account.login_method = 'manual'
            account.email_verified_at = timezone.now()
            account.set_password(self.password)
            account.save(update_fields=['email', 'login_method', 'email_verified_at', 'password'])

        for account, password in (
            (self.admin, 'Initial!Admin2026'),
            (self.staff, self.password),
            (self.student, self.password),
        ):
            with self.subTest(role=account.role):
                result = self.login(account.email, password)
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.data['user']['role'], account.role)
                self.assertIn('access', result.data)

    def test_manual_invitation_never_grants_full_access_before_permanent_password(self):
        notice = invite_manual(self.student, actor=self.staff, enrollment=self.enrollment)
        body, html = mail_contents(notice)
        temporary = re.search(r'Temporary password: (\S+)', body).group(1)
        token = self.link(notice)
        self.assertRegex(temporary, r'^[a-hj-km-np-zA-HJ-KM-NP-Z2-9!@#]{10}$')
        self.assertRegex(temporary, r'[a-z]')
        self.assertRegex(temporary, r'[A-Z]')
        self.assertRegex(temporary, r'[2-9]')
        self.assertEqual(sum(character in '!@#' for character in temporary), 1)
        self.assertNotIn(temporary, notice.body)
        self.assertNotIn(token['token'], notice.body)
        self.assertEqual(notice.html_body, '')
        self.assertTrue(self.student.check_password(temporary))
        self.assertIn('SB-logo.png', html)
        self.assertIn('Davao del Norte State College', html)
        self.assertIn('Verify email', html)
        self.assertIn('24 hours', body)
        self.assertTrue(mail_recipient_is_current(notice))
        legacy_token = str(RefreshToken.for_user(self.student).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {legacy_token}')
        self.assertEqual(self.client.get(reverse('me')).status_code, 401)
        self.client.credentials()
        self.assertEqual(self.login(self.student.email, temporary).status_code, 403)
        self.assertEqual(self.confirm(token).status_code, 200)
        self.assertEqual(self.confirm(token).status_code, 400)
        result = self.login(self.student.email, temporary)
        self.assertEqual(set(result.data), {'password_change_token'})
        restricted = {'token': result.data['password_change_token'], 'mode': 'first-password'}
        for invalid in ('Ab1!', 'lowercase42!', 'UPPERCASE42!', 'WithoutNumber!', 'WithoutSymbol42'):
            self.assertEqual(self.confirm({**restricted, 'password': invalid}).status_code, 400)
        self.assertEqual(self.confirm({**restricted, 'password': self.password}).status_code, 200)
        self.assertEqual(self.confirm({**restricted, 'password': self.password}).status_code, 400)
        self.assertEqual(self.login(self.student.email, temporary).status_code, 401)
        self.assertIn('access', self.login(self.student.email, self.password).data)
        notice.refresh_from_db()
        self.assertEqual(notice.body, '')

    def test_admin_recovers_only_through_the_approved_verified_inbox(self):
        forgot = reverse('forgot_password')
        self.client.post(forgot, {'email': self.admin.email}, format='json')
        self.assertFalse(EmailNotice.objects.exists())
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.post(reverse('verify_admin_recovery')).status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(reverse('verify_admin_recovery')).status_code, 200)
        self.client.force_authenticate(None)
        verification = EmailNotice.objects.get(key__startswith=SECRET_MAIL)
        self.assertEqual(verification.recipient, 'private@example.invalid')
        self.assertEqual(self.confirm(self.link(verification)).status_code, 200)
        issued = self.login(self.admin.email, 'Initial!Admin2026').data
        response = self.client.post(forgot, {'email': self.admin.email}, format='json')
        unknown = self.client.post(forgot, {'email': 'someone@dnsc.edu.ph'}, format='json')
        self.assertEqual(response.data, unknown.data)
        reset_mail = EmailNotice.objects.exclude(pk=verification.pk).get()
        self.assertEqual(reset_mail.recipient, 'private@example.invalid')
        text, html = mail_contents(reset_mail)
        self.assertIn('SB-logo.png', html)
        for version in (text, html):
            self.assertIn('Select Reset password to choose a new password.', version)
            self.assertIn('The link expires in 30 minutes.', version)
        link = self.link(reset_mail)
        self.assertEqual(self.confirm({**link, 'mode': 'verify'}).status_code, 400)
        self.assertEqual(self.confirm({**link, 'password': self.password}).status_code, 200)
        confirmation = EmailNotice.objects.get(subject='Your SkillBridge password changed')
        self.assertIn('SB-logo.png', confirmation.html_body)
        self.assertNotIn(self.password, confirmation.html_body)
        self.assertEqual(self.client.post(reverse('refresh'), {'refresh': issued['refresh']}, format='json').status_code, 401)
        self.assertIn('access', self.login(self.admin.email, self.password).data)

    def test_password_reset_rejects_the_link_at_its_thirty_minute_deadline(self):
        self.admin.verified_recovery_email = 'private@example.invalid'
        self.admin.save(update_fields=['verified_recovery_email'])
        now = timezone.now()
        forgot = reverse('forgot_password')
        with patch('django.utils.timezone.now', return_value=now):
            response = self.client.post(forgot, {'email': self.admin.email}, format='json')
        self.assertEqual(response.status_code, 200)
        challenge = AccountChallenge.objects.get(account=self.admin, purpose='reset')
        self.assertEqual(challenge.expires_at, now + timedelta(minutes=30))
        expired_link = self.link(EmailNotice.objects.get())

        with patch('django.utils.timezone.now', return_value=challenge.expires_at):
            rejected = self.confirm({**expired_link, 'password': self.password})
            self.assertEqual(rejected.status_code, 400)
            self.assertIn('expired', str(rejected.data['token']))
            response = self.client.post(forgot, {'email': self.admin.email}, format='json')
            self.assertEqual(response.status_code, 200)
            replacement = AccountChallenge.objects.exclude(pk=challenge.pk).get(account=self.admin, purpose='reset')
            fresh_link = self.link(EmailNotice.objects.get(key=f'{SECRET_MAIL}{replacement.pk}'))
            self.assertNotEqual(fresh_link['token'], expired_link['token'])
            self.assertEqual(self.confirm({**fresh_link, 'password': self.password}).status_code, 200)

    def test_staff_changes_require_managed_enrollment_and_current_confirmation(self):
        endpoint = reverse('student_access', args=[self.batch.pk, self.student.pk])
        values = {'email': 'new@example.invalid', 'login_method': 'manual', 'identity_confirmed': True}
        wrong_staff = User.objects.create_user('outside@dnsc.edu.ph', role='instructor', name='Outside', is_approved=True)
        self.client.force_authenticate(wrong_staff)
        self.assertEqual(self.client.post(endpoint, values, format='json').status_code, 404)
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.post(endpoint, {**values, 'login_method': 'google'}, format='json').status_code, 400)
        self.assertEqual(self.client.post(endpoint, {**values, 'identity_confirmed': False}, format='json').status_code, 400)
        self.assertEqual(self.client.post(endpoint, values, format='json').status_code, 200)
        notice = EmailNotice.objects.get()
        self.assertEqual(self.student.email, 'student@dnsc.edu.ph')
        self.client.force_authenticate(None)
        self.assertEqual(self.confirm(self.link(notice)).status_code, 200)
        self.student.refresh_from_db()
        self.assertEqual((self.student.email, self.student.sign_in_method), ('new@example.invalid', 'manual'))
        self.assertTrue(ManagementAction.objects.filter(actor=self.staff, action='account.changed').exists())
        self.assertNotIn('new@example.invalid', str(list(ManagementAction.objects.values_list('metadata', flat=True))))

    def test_expired_or_reissued_links_are_unusable(self):
        first = invite_manual(self.student)
        first_link = self.link(first)
        second = invite_manual(self.student)
        self.assertEqual(self.confirm(first_link).status_code, 400)
        AccountChallenge.objects.filter(pk=second.key.removeprefix(SECRET_MAIL)).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.confirm(self.link(second)).status_code, 400)

    def test_enrollment_preview_keeps_existing_method_and_new_manual_choice(self):
        self.student.school_id = '2026-01001'
        self.student.course = 'BSIT'
        self.student.save(update_fields=['school_id', 'course'])
        items = [
            {'school_id': self.student.school_id, 'email': self.student.email, 'course': 'BSIT',
             'name': self.student.name, 'login_method': 'manual'},
            {'school_id': '2026-01002', 'email': 'new-member@example.invalid', 'course': 'BSIT',
             'name': 'New member', 'login_method': 'manual'},
            {'school_id': '2026-01003', 'email': 'google-member@dnsc.edu.ph', 'course': 'BSIT',
             'name': 'Google member'},
        ]
        self.client.force_authenticate(self.staff)
        endpoint = f'/api/instructor/batches/{self.batch.pk}/enroll/'
        google_preview = self.client.post(endpoint + 'preview/', {
            'students': [{**items[1], 'login_method': 'google'}],
        }, format='json')
        self.assertEqual(google_preview.data['rows'][0]['status'], 'invalid')
        self.assertTrue(google_preview.data['rows'][0]['google_requires_dnsc'])
        preview = self.client.post(endpoint + 'preview/', {'students': items}, format='json')
        self.assertEqual(preview.status_code, 200)
        self.assertEqual([row['login_method'] for row in preview.data['rows']], ['google', 'manual', 'google'])
        result = self.client.post(endpoint, {
            'students': preview.data['rows'], 'review_token': preview.data['review_token'],
        }, format='json')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data['summary']['enrolled'], 2)
        manual = User.objects.get(email=items[1]['email'])
        self.assertEqual(manual.sign_in_method, 'manual')
        invitation = EmailNotice.objects.get(student=manual, key__startswith=SECRET_MAIL)
        roster = self.client.get(reverse('enrollment_emails', args=[self.batch.pk])).data
        row = next(row for row in roster['rows'] if row['student_id'] == manual.pk)
        self.assertTrue(row['eligible'])
        self.assertEqual((row['status'], row['notice']['id']), ('queued', str(invitation.pk)))
        existing = self.client.post(endpoint + 'preview/', {
            'students': [{**items[1], 'login_method': 'google'}],
        }, format='json').data['rows'][0]
        self.assertEqual((existing['status'], existing['login_method']), ('already_enrolled', 'manual'))
        from .email_outbox import enrollment_content
        _, body, html = enrollment_content(manual, self.batch)
        self.assertIn('existing SkillBridge email and password', body)
        self.assertIn('existing SkillBridge email and password', html)
        self.assertIn('SB-logo.png', html)
        self.student.refresh_from_db()
        self.assertEqual(self.student.sign_in_method, 'google')

    def test_manual_instructor_can_use_personal_email(self):
        self.client.force_authenticate(self.admin)
        endpoint = reverse('admin_instructors')
        values = {'email': 'new-instructor@example.invalid', 'name': 'New Instructor', 'instructor_id': '2026-02001'}
        self.assertEqual(self.client.post(endpoint, values, format='json').status_code, 400)
        created = self.client.post(endpoint, {**values, 'login_method': 'manual'}, format='json')
        self.assertEqual(created.status_code, 201)
        instructor = User.objects.get(email=values['email'])
        self.assertEqual(instructor.sign_in_method, 'manual')
        self.assertIsNone(instructor.email_verified_at)
        notice = EmailNotice.objects.get(student=instructor, recipient=values['email'], key__startswith=SECRET_MAIL)
        original_link = self.link(notice)
        replacement = 'corrected-instructor@example.invalid'
        corrected = self.client.patch(reverse('admin_account_detail', args=[instructor.pk]), {'email': replacement}, format='json')
        self.assertEqual(corrected.status_code, 200)
        notice = EmailNotice.objects.get(student=instructor, recipient=replacement, key__startswith=SECRET_MAIL)
        self.client.force_authenticate(None)
        self.assertEqual(self.confirm(original_link).status_code, 400)
        self.assertEqual(self.confirm(self.link(notice)).status_code, 200)
        instructor.refresh_from_db()
        self.assertEqual(instructor.email, replacement)
        self.assertIsNotNone(instructor.email_verified_at)

    def test_google_sign_in_pins_subject_and_denies_a_changed_identity(self):
        claims = {'email': self.student.email, 'email_verified': True, 'hd': 'dnsc.edu.ph', 'sub': 'synthetic-google-id'}
        provider = Mock(status_code=200)
        provider.json.return_value = claims
        with patch('api.views._google_userinfo', return_value=provider):
            response = self.client.post(reverse('google_login'), {'token': 'synthetic'}, format='json')
            self.assertEqual(response.status_code, 200)
            self.student.refresh_from_db()
            self.assertEqual(self.student.google_subject, claims['sub'])
            provider.json.return_value = {**claims, 'sub': 'different-identity'}
            denied = self.client.post(reverse('google_login'), {'token': 'synthetic'}, format='json')
            self.assertEqual(denied.status_code, 403)
