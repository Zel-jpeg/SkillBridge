from datetime import timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from .management_access import record_action
from .models import Assessment, Batch, BatchEnrollment, ManagementAction, User, UserNotification
from .notifications import notify_users


class SectionIActivityTests(TestCase):
    def setUp(self):
        self.admin = self.account('admin')
        self.instructor = self.account('instructor')
        self.student = self.account('student')
        self.other = self.account('student', 'other')
        self.batch = Batch.objects.create(name='Managed cohort', instructor=self.instructor, created_by=self.admin)
        self.foreign = Batch.objects.create(name='Other cohort', instructor=self.admin)
        self.enrollment = BatchEnrollment.objects.create(student=self.student, batch=self.batch)
        BatchEnrollment.objects.create(student=self.other, batch=self.foreign)
        self.client = APIClient()

    def account(self, role, prefix=None):
        return User.objects.create(email=f'{prefix or role}@example.invalid', role=role,
                                   name=prefix or role, is_active=True, is_approved=True)

    def test_student_scope_matches_both_current_batch_and_subject(self):
        completed = record_action(self.student, 'assessment.submit', 'assessment', 1, self.batch.pk,
                                  activity_description='Completed Assessment 1', activity_key='test-submission')
        record_action(self.student, 'assessment.submit', 'assessment', 1, self.batch.pk,
                      activity_description='Completed Assessment 1', activity_key='test-submission')
        record_action(self.student, 'account.sign_out', 'user', self.student.pk)
        record_action(self.student, 'assessment.submit', 'assessment', 2, self.foreign.pk)
        record_action(self.other, 'assessment.submit', 'assessment', 1, self.foreign.pk)
        reviewed = record_action(self.admin, 'attempt.retake_request_review', 'student', self.student.pk, self.batch.pk,
                                 activity_description='Assessment retake approved')
        self.client.force_authenticate(self.instructor)
        result = self.client.get(reverse('activity_history'), {'view': 'my-students', 'module': 'assessment'})
        self.assertEqual(result.status_code, 200)
        self.assertEqual([row['id'] for row in result.data['results']], [completed.pk])
        matches = self.client.get(reverse('activity_history'), {'view': 'my-students', 'q': self.student.name})
        self.assertEqual([row['id'] for row in matches.data['results']], [reviewed.pk, completed.pk])
        self.assertEqual(matches.data['results'][0]['student_name'], self.student.name)
        self.enrollment.delete()
        self.assertEqual(self.client.get(reverse('activity_history'), {'view': 'my-students'}).data['count'], 0)

    def test_read_open_and_mark_all_are_recipient_scoped(self):
        notify_users([self.student.pk], source_key='initial', kind='assessment', title='Initial')
        notify_users([self.student.pk], source_key='initial', kind='assessment', title='Retry')
        notify_users([self.other.pk], source_key='initial', kind='assessment', title='Other')
        self.client.force_authenticate(self.student)
        history = reverse('notification_history')
        inbox = self.client.get(history).data
        self.assertEqual(inbox['unread'], 1)
        row = UserNotification.objects.get(recipient=self.student)
        foreign = UserNotification.objects.get(recipient=self.other)
        url = reverse('update_notification', args=[row.pk])
        self.assertEqual(self.client.post(reverse('update_notification', args=[foreign.pk]),
                                          {'action': 'open'}, format='json').status_code, 404)
        notify_users([self.student.pk], source_key='new', kind='assessment', title='New during mark all')
        result = self.client.post(reverse('update_all_notifications'),
                                  {'action': 'read-all', 'through': inbox['through']}, format='json')
        self.assertEqual(result.data['updated'], 1)
        self.assertEqual(self.client.get(history, {'view': 'unread'}).data['unread'], 1)
        row.refresh_from_db()
        self.assertIsNotNone(row.read_at)
        self.assertIsNone(row.first_opened_at)
        first_open = self.client.post(url, {'action': 'open'}, format='json').data['first_opened_at']
        self.assertIsNotNone(first_open)
        self.client.post(url, {'action': 'unread'}, format='json')
        row.refresh_from_db()
        self.assertIsNone(row.read_at)
        self.assertEqual(self.client.post(url, {'action': 'open'}, format='json').data['first_opened_at'], first_open)

    def test_activity_search_keeps_student_and_admin_filters_in_scope(self):
        submitted = record_action(self.student, 'assessment.submit', 'assessment', 1, self.batch.pk,
                                  activity_description='Completed the safety assessment')
        record_action(self.other, 'assessment.submit', 'assessment', 1, self.foreign.pk,
                      activity_description='Completed the safety assessment')
        access = record_action(self.instructor, 'account.sign_in', 'user', self.instructor.pk,
                               activity_description='Signed in')
        history = reverse('activity_history')
        self.client.force_authenticate(self.student)
        mine = self.client.get(history, {'q': 'SAFETY', 'module': 'assessment', 'status': 'success'})
        self.assertEqual([row['id'] for row in mine.data['results']], [submitted.pk])
        self.assertEqual(self.client.get(history, {'view': 'students', 'q': 'SAFETY'}).status_code, 403)
        self.client.force_authenticate(self.admin)
        instructors = self.client.get(history, {'view': 'instructors', 'q': 'signed', 'module': 'account'})
        self.assertEqual([row['id'] for row in instructors.data['results']], [access.pk])
        students = self.client.get(history, {'view': 'students', 'q': 'safety', 'person': self.student.pk})
        self.assertEqual([row['id'] for row in students.data['results']], [submitted.pk])

    def test_explicit_sign_out_is_idempotent_for_same_access_token(self):
        token = RefreshToken.for_user(self.student).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        for _ in range(2):
            self.assertEqual(self.client.post(reverse('sign_out')).status_code, 204)
        self.assertEqual(ManagementAction.objects.get(action='account.sign_out').description, 'Signed out')

    def test_deadline_job_is_idempotent_and_checks_current_enrollment(self):
        assessment = Assessment.objects.create(title='Required assessment', batch=self.batch, created_by=self.instructor,
                                               due_at=timezone.now() + timedelta(hours=70), is_required=True,
                                               publication_status='published')
        call_command('notify_assessment_deadlines')
        call_command('notify_assessment_deadlines')
        row = UserNotification.objects.get()
        self.assertEqual(row.recipient, self.student)
        self.assertIn('72 hours', row.title)
        assessment.due_at = timezone.now() + timedelta(hours=45)
        assessment.save(update_fields=['due_at'])
        call_command('notify_assessment_deadlines')
        self.assertEqual(UserNotification.objects.filter(recipient=self.student).count(), 2)
        with patch('django.utils.timezone.now', return_value=assessment.due_at - timedelta(hours=24)):
            call_command('notify_assessment_deadlines')
            call_command('notify_assessment_deadlines')
        self.assertEqual(UserNotification.objects.filter(recipient=self.student, title__contains='24 hours').count(), 1)
        self.enrollment.delete()
        assessment.due_at = timezone.now() + timedelta(hours=22)
        assessment.save(update_fields=['due_at'])
        call_command('notify_assessment_deadlines')
        self.assertEqual(UserNotification.objects.filter(recipient=self.student).count(), 3)

    def test_announcements_recheck_scope_for_feeds_and_stored_bell_notices(self):
        publish = reverse('announcements')
        payload = dict(title='A scoped update', message='A notice for this cohort', audience='batch',
                       batch_ids=[self.batch.pk], important=True)
        self.client.force_authenticate(self.instructor)
        foreign = self.client.post(publish, {**payload, 'batch_ids': [self.foreign.pk], 'confirm': True}, format='json')
        self.assertEqual(foreign.status_code, 403)
        preview = self.client.post(publish, {**payload, 'preview': True}, format='json')
        self.assertEqual(preview.data, {'audience': self.batch.name, 'recipient_count': 2})
        created = self.client.post(publish, {**payload, 'confirm': True}, format='json')
        self.assertEqual(created.status_code, 201)
        detail = reverse('announcement_detail', args=[created.data['id']])
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.get(reverse('notification_history')).data['count'], 0)
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.get(detail).status_code, 200)
        self.assertEqual(self.client.get(publish, {'view': 'important'}).data['count'], 1)
        notice = UserNotification.objects.get(recipient=self.student)
        self.client.post(reverse('update_notification', args=[notice.pk]), {'action': 'read'}, format='json')
        self.client.force_authenticate(self.instructor)
        self.assertEqual(self.client.patch(detail, {**payload, 'title': 'Revised notice'}, format='json').status_code, 200)
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.get(reverse('notification_history')).data['unread'], 0)
        self.assertEqual(self.client.get(reverse('notification_history')).data['results'][0]['title'], 'Revised notice')
        late = self.account('student', 'late')
        BatchEnrollment.objects.create(student=late, batch=self.batch)
        self.client.force_authenticate(late)
        self.assertEqual(self.client.get(detail).status_code, 200)
        self.assertEqual(self.client.get(reverse('notification_history')).data['count'], 0)
        self.enrollment.delete()
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.get(reverse('notification_history')).data['count'], 0)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.patch(detail, {'withdraw': True}, format='json').status_code, 200)
        self.client.force_authenticate(late)
        self.assertEqual(self.client.get(detail).status_code, 404)
