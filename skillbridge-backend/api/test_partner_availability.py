"""Synthetic rollover, scope and privacy checks on an isolated database."""
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import Batch, BatchEnrollment, Company, ManagementAction, OJTPlacement, Position, User
from .test_coordinator_catalog import CoordinatorFixtures


class AvailabilityTests(CoordinatorFixtures, APITestCase):
    def setUp(self):
        super().setUp()
        self.company = Company.objects.create(name='Practice office', management_program=self.program)
        self.opening = self.position('Records')
        self.base = f'/api/management/programs/{self.program.pk}/'
        self.url = self.base + 'availability/'
        self.contacts = self.base + f'partners/{self.company.pk}/office/'
        self.batch = Batch.objects.create(name='Current', program=self.program,
            institute=self.program.institute, instructor=self.owner)

    def position(self, title):
        row = Position.objects.create(company=self.company, title=title, slots_available=6,
            eligibility_configured_at=timezone.now(), management_program=self.program)
        row.eligible_programs.set([self.program, self.other])
        return row

    def place(self, index, batch, suggested=False):
        student = User.objects.create_user(f'roster{index}@example.invalid', role='student', is_approved=True)
        if batch:
            BatchEnrollment.objects.create(student=student, batch=batch)
        return OJTPlacement.objects.create(student=student, batch=batch, company=self.company,
            position=self.opening, status='suggested' if suggested else 'approved', is_active_suggestion=suggested)

    def rows(self, **filters):
        response = self.client.get(self.url, filters)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['results']

    def change(self, row, action='keep', **extra):
        return {'id': row['id'], 'revision': row['revision'], 'action': action, **extra}

    def save(self, *rows):
        return self.client.post(self.url, {'items': rows}, format='json')

    def test_pages_search_and_bounded_queries(self):
        for index in range(12):
            self.position(f'Intake {index:02}')
        with CaptureQueriesContext(connection) as one:
            self.rows(page_size=1)
        with CaptureQueriesContext(connection) as many:
            self.assertEqual(len(self.rows(page_size=50)), 13)
        self.assertLessEqual(len(many), len(one) + 1)
        data = self.client.get(self.url, {'search': 'intake', 'page': 999}).data
        self.assertEqual((data['page'], data['count'], len(data['results'])), (2, 12, 4))
        self.assertEqual(data['results'][0]['title'], 'Intake 08')
        self.assertEqual(len(self.rows(search='practice office', status='review')), 8)
        self.assertEqual(self.rows(status='archived'), [])
        self.assertEqual(self.client.get(self.url, {'status': 'wrong'}).status_code, 400)

    def test_shared_capacity_and_history_survive_rollover(self):
        old = Batch.objects.create(name='Earlier', program=self.other, institute=self.other.institute,
                                   instructor=self.foreign)
        self.place(1, self.batch)
        self.place(2, old)
        self.place(3, old)
        self.place(4, self.batch, suggested=True)
        row = self.rows()[0]
        self.assertEqual((row['approved'], row['suggested'], row['remaining'], row['available']), (3, 1, 3, 2))
        old.status = 'archived'
        old.save()
        self.assertEqual(self.save(self.change(row)).status_code, 409)
        row = self.rows()[0]
        self.assertEqual((row['slots'], row['approved'], row['available']), (6, 1, 4))
        self.assertEqual(self.save(self.change(row, 'update', slots=0)).status_code, 409)
        self.assertEqual(self.save(self.change(row, 'archive')).status_code, 409)
        self.assertEqual(self.save(self.change(row, 'update', slots=4)).status_code, 200)
        self.assertEqual(OJTPlacement.objects.filter(status='approved').count(), 3)
        self.assertEqual(self.rows(status='review'), [])
        self.batch.archived_at = timezone.now()
        self.batch.status = 'archived'
        self.batch.save()
        self.assertEqual(self.rows(status='review')[0]['slots'], 4)

    def test_conflict_is_atomic_and_review_is_advisory(self):
        second = self.position('Zeta')
        a, b = self.rows()
        self.assertTrue(a['needs_review'])
        self.assertFalse(ManagementAction.objects.filter(action='position.confirm').exists())
        Position.objects.filter(pk=second.pk).update(slots_available=9)
        result = self.save(self.change(a, 'update', slots=3), self.change(b))
        self.assertEqual(result.status_code, 409)
        self.assertEqual(result.data['conflicts'][0]['current']['slots'], 9)
        self.opening.refresh_from_db()
        self.assertEqual(self.opening.slots_available, 6)
        a, b = self.rows()
        self.assertEqual(self.save(self.change(a), self.change(b, 'update', slots=0)).status_code, 200)
        self.assertEqual(len(self.rows(status='unavailable')), 1)
        self.assertEqual(self.rows(status='review'), [])
        self.assertEqual(ManagementAction.objects.filter(action='position.confirm').count(), 2)

    def test_archive_releases_only_suggestions_and_restore_respects_partner(self):
        self.place(1, self.batch, suggested=True)
        self.assertEqual(self.save(self.change(self.rows()[0], 'archive')).status_code, 200)
        self.assertFalse(OJTPlacement.objects.filter(is_active_suggestion=True).exists())
        self.assertEqual(self.rows(status='active'), [])
        archived = self.rows(status='archived')[0]
        self.company.archived_at = timezone.now()
        self.company.save()
        self.assertEqual(self.save(self.change(archived, 'restore')).status_code, 409)
        self.assertEqual(self.save(self.change(self.rows()[0], 'restore')).status_code, 409)
        self.company.archived_at = None
        self.company.save()
        self.assertEqual(self.save(self.change(self.rows()[0], 'restore')).status_code, 200)
        self.assertEqual(self.rows()[0]['slots'], 6)

    def test_revocation_and_cross_scope(self):
        item = self.change(self.rows()[0])
        contact = self.client.get(self.contacts).data
        self.grant.delete()
        self.assertEqual(self.save(item).status_code, 404)
        self.assertEqual(self.client.patch(self.contacts, contact, format='json').status_code, 404)
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.get(self.contacts).status_code, 404)
        other = self.url.replace(f'/{self.program.pk}/', f'/{self.other.pk}/')
        self.assertEqual(self.client.get(other).data['count'], 1)
        self.assertEqual(self.client.post(other, {'items': [item]}, format='json').status_code, 409)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.save(self.change(self.rows()[0])).status_code, 200)

    def test_office_fields_are_private_and_can_be_cleared(self):
        data = self.client.get(self.contacts).data
        self.assertIsNone(data['office_email'])
        data.update(office_email='office@example.org', office_phone='+63 82 123 4567')
        response = self.client.patch(self.contacts, data, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(self.client.patch(self.contacts, data, format='json').status_code, 409)
        self.client.force_authenticate(self.peer)
        current = self.client.get(self.contacts).data
        self.assertEqual(current['office_phone'], data['office_phone'])
        for invalid in [{'office_email': 'invalid'}, {'office_phone': '1234abc'}, {'office_phone': 123}]:
            self.assertEqual(self.client.patch(self.contacts, {**current, **invalid}, format='json').status_code, 400)
        self.client.force_authenticate(self.admin)
        admin_url = f'/api/admin/partners/{self.company.pk}/office/'
        self.assertEqual(self.client.get(admin_url).data['office_email'], data['office_email'])
        student = self.place(5, self.batch).student
        for path in ('/api/admin/companies/', self.base+'partners/', self.url,
                     f'/api/instructor/batches/{self.batch.pk}/closeout/'):
            result = self.client.get(path)
            self.assertEqual(result.status_code, 200, path)
            self.assertNotIn('office_email', str(result.data))
            self.assertNotIn(data['office_phone'], str(result.data))
        self.assertNotIn(data['office_email'], str(list(ManagementAction.objects.values())))
        self.client.force_authenticate(student)
        for path in (self.contacts, self.url, admin_url):
            self.assertEqual(self.client.get(path).status_code, 403)
        result = self.client.get('/api/student/companies/')
        self.assertEqual(result.status_code, 200)
        self.assertNotIn('office_', str(result.data))
        self.client.force_authenticate(self.admin)
        changed = self.client.patch(admin_url, {**current, 'office_email': '', 'office_phone': '082 123 4567'}, format='json')
        self.assertIsNone(changed.data['office_email'])
        self.assertEqual(changed.data['office_phone'], '082 123 4567')
        self.assertIsNone(self.client.patch(admin_url, {**changed.data, 'office_phone': ''}, format='json').data['office_phone'])
