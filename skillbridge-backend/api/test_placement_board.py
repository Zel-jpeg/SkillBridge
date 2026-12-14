from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, IntegrityError
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from . import test_concurrent_workflows as race
from . import tests as fixtures
from .models import Batch, BatchEnrollment, Company, OJTPlacement, Position, User
from .placement_drafts import context, digest
from .test_coordinator_catalog import CoordinatorFixtures

BOARD = '/api/placements/board/'
DRAFT = '/api/placements/draft/'


class BoardTests(APITestCase):
    def setUp(self):
        fixtures.OJTPlacementAPITests.setUp(self)
        User.objects.filter(role='student').update(is_approved=True)
        self.client.force_authenticate(self.instructor)

    def decide(self, action='assign', current=None, **extra):
        data = {'action': action, 'student_id': self.student_one.pk, 'batch_id': self.batch.pk,
                'position_id': self.position.pk, 'sync_key': self.client.get(DRAFT).data['sync_key']}
        if current:
            data.update(placement_id=current['id'], updated_at=current['updated_at'])
        return self.client.post(BOARD, {**data, **extra}, format='json')

    def test_lifecycle_snapshots_and_replay(self):
        first = self.decide(remarks='First note')
        self.assertEqual(first.status_code, 201, first.data)
        old = first.data['placement']
        self.assertEqual(self.decide().status_code, 409)
        changed = self.decide('edit', old, remarks='Reviewed').data['placement']
        self.assertEqual(self.decide('remove', old, remarks='stale').status_code, 409)
        self.client.force_authenticate(self.admin)
        moved = self.decide('transfer', changed, position_id=self.other_position.pk, remarks='New')
        self.assertEqual(moved.status_code, 200, moved.data)
        source = OJTPlacement.objects.get(pk=old['id'])
        self.assertEqual((source.status, source.match_score_at_assignment), ('removed', 95))
        self.assertIn('Reviewed', source.remarks)
        self.assertEqual(self.decide('transfer', changed, position_id=self.other_position.pk).status_code, 409)
        new = moved.data['placement']
        self.assertEqual(new['recommendation_id'], self.other_recommendation.pk)
        self.assertEqual(self.decide('remove', new).status_code, 400)
        self.assertEqual(self.decide('remove', new, remarks='Return').status_code, 200)
        self.assertFalse(OJTPlacement.objects.filter(status='approved').exists())
        self.assertIn(self.student_one.pk, [s['student']['id'] for s in self.client.get(DRAFT).data['students']])

    def test_transfer_rollback_and_stale_review(self):
        old = self.decide().data['placement']
        self.assertEqual(self.decide('transfer', old, position_id=self.other_position.pk, sync_key='old').status_code, 409)
        with patch('api.views._manual_approval', side_effect=IntegrityError):
            self.assertEqual(self.decide('transfer', old, position_id=self.other_position.pk).status_code, 409)
        self.assertEqual(OJTPlacement.objects.get(pk=old['id']).status, 'approved')
        self.other_position.archived_at = timezone.now()
        self.other_position.save()
        self.assertEqual(self.decide('transfer', old, position_id=self.other_position.pk).status_code, 409)

    def test_hold_profile_and_ineligible_enrollment(self):
        sync = self.client.post(DRAFT, {'action': 'sync'}, format='json')
        self.assertEqual(sync.status_code, 200)
        self.assertEqual(self.decide().status_code, 409)
        own = self.decide(position_id=self.other_position.pk)
        self.assertEqual(own.status_code, 201, own.data)
        self.client.post(DRAFT, {'action': 'sync'}, format='json')
        self.assertEqual(self.decide('transfer', own.data['placement']).status_code, 409)
        self.assertEqual(self.decide(student_id=self.student_three.pk, batch_id=self.other_batch.pk).status_code, 403)
        BatchEnrollment.objects.filter(student=self.student_two).update(profile_review_required=True)
        self.assertEqual(self.decide(student_id=self.student_two.pk).status_code, 409)
        self.client.force_authenticate(self.student_two)
        self.assertEqual(self.client.post(BOARD, {}).status_code, 403)

    def test_manual_without_evidence_and_archived_batch(self):
        target = Position.objects.create(company=self.company, title='Manual', slots_available=1)
        result = self.decide(position_id=target.pk).data['placement']
        self.assertIsNone(result['recommendation_id'])
        Batch.objects.filter(pk=self.batch.pk).update(status='archived')
        self.assertEqual(self.decide('edit', result, remarks='Blocked').status_code, 403)


class ScopeTests(CoordinatorFixtures, APITestCase):
    def test_batch_ownership_program_sharing_and_revocation(self):
        batch = Batch.objects.create(name='A', instructor=self.owner, program=self.program, institute=self.program.institute)
        student = User.objects.create_user('board@example.invalid', role='student', is_approved=True)
        BatchEnrollment.objects.create(batch=batch, student=student)
        company = Company.objects.create(name='Sample')
        target = Position.objects.create(company=company, title='Shared', slots_available=1, eligibility_configured_at=timezone.now())
        target.eligible_programs.add(self.other)

        def decide():
            return self.client.post(BOARD, {'action': 'assign', 'student_id': student.pk, 'batch_id': batch.pk,
                'position_id': target.pk, 'sync_key': self.client.get(DRAFT).data['sync_key']}, format='json')

        self.assertEqual(decide().status_code, 409)
        target.eligible_programs.add(self.program)
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.client.get(DRAFT).data['students'], [])
        self.assertEqual(decide().status_code, 403)
        self.client.force_authenticate(self.owner)
        approved = decide().data['placement']
        self.grant.is_active = False
        self.grant.save()
        self.assertEqual(self.client.post(BOARD, {'student_id': student.pk, 'batch_id': batch.pk, 'action': 'remove',
            'placement_id': approved['id'], 'updated_at': approved['updated_at'], 'remarks': 'Blocked'}, format='json').status_code, 403)
        self.assertEqual(self.client.get('/api/placements/suggestions/').data['approved_placements'], [])


@skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL')
class TransferRaceTests(TransactionTestCase):
    new_assessment = race.ConcurrentWorkflowTests.new_assessment
    setUp = race.ConcurrentWorkflowTests.setUp
    request = race.ConcurrentWorkflowTests.request

    def test_two_transfers_to_last_slot_preserve_loser(self):
        source = Position.objects.create(company=self.company, title='Source', slots_available=2)
        originals = [OJTPlacement.objects.create(company=self.company, position=source,
            student=s, batch=self.batch, status='approved') for s in self.students]
        key = digest([context()['signature'], 0])
        barrier = Barrier(2)
        def move(row):
            return self.request(self.owner.pk, 'post', BOARD, {'action': 'transfer', 'student_id': row.student_id,
                'batch_id': self.batch.pk, 'placement_id': row.pk, 'updated_at': row.updated_at.isoformat(),
                'position_id': self.position.pk, 'sync_key': key}, barrier=barrier)[0]
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(move, originals)), [200, 409])
        approvals = OJTPlacement.objects.filter(status='approved')
        self.assertCountEqual(approvals.values_list('position_id', flat=True), [source.pk, self.position.pk])
        self.assertEqual(approvals.values('student_id').distinct().order_by().count(), 2)
