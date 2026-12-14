"""Question Bank authoring and immutable assessment copies."""
from uuid import uuid4
from rest_framework.test import APITestCase
from . import test_framework_authoring as fixture
from .models import Assessment, BatchEnrollment, InstructorAssignment, ManagementAction, SkillScore, StudentResponse

URL = '/api/question-bank/'


class BankTests(APITestCase):
    setUp = fixture.FrameworkAuthoringTests.setUp
    question = fixture.FrameworkAuthoringTests.question
    create = fixture.FrameworkAuthoringTests.create

    def save_bank(self, *items, **extra):
        return self.client.post(URL, {'program_id': self.program.id, 'request_id': str(uuid4()),
            'items': items or [self.question()], **extra}, format='json')

    def action(self, row, action, **extra):
        return self.client.patch(f"{URL}{row['id']}/", {'revision': row['revision'], 'action': action, **extra}, format='json')

    def preview(self, *rows):
        return self.client.post(URL+'preview/', {'items': list(rows)}, format='json')

    def test_keys_and_access_are_scoped_on_every_request(self):
        first, second = self.save_bank(self.question(), self.question(question_text='Other stem')).data['items']
        self.assertNotIn('choices', str(self.client.get(URL).data))
        self.assertIn('Reviewed record', str(self.preview(first).data))
        for actor in (self.peer, self.admin):
            self.client.force_authenticate(actor)
            self.assertEqual(self.client.get(URL).data['total'], 0)
            self.assertEqual(self.preview(first).status_code, 409)
        self.client.force_authenticate(self.owner)
        shared = self.action(first, 'share').data
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.client.get(URL).data['total'], 1)
        self.assertEqual(self.preview(shared, second).status_code, 409)
        self.assertEqual(self.preview(shared).status_code, 200)
        self.assertEqual(self.action(shared, 'archive').status_code, 403)
        InstructorAssignment.objects.filter(instructor=self.peer).update(is_active=False)
        self.assertEqual(self.client.get(URL).data['total'], 0)
        self.assertEqual(self.preview(shared).status_code, 409)
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.get(URL).status_code, 403)
        self.assertEqual(self.preview(shared).status_code, 403)
        self.assertEqual(self.save_bank().status_code, 403)

    def test_atomic_dedup_and_invalid_keys(self):
        for question in [self.question(category_id=None), self.question(category_id=self.foreign_category.pk),
                         self.question(choices=[]), self.question(question_type='truefalse'),
                         self.question(question_type='identification', choices=[], correct_answer='')]:
            self.assertIn(self.save_bank(self.question(), question).status_code, (400,404))
        self.assertEqual(self.client.get(URL).data['total'], 0)
        nonce = str(uuid4())
        saved = self.save_bank(request_id=nonce)
        self.assertEqual(saved.status_code, 201, saved.data)
        self.assertEqual(self.save_bank(request_id=nonce).data, saved.data)
        self.assertEqual(self.save_bank().status_code, 409)
        self.assertEqual(self.save_bank(allow_duplicates=True).status_code, 201)
        self.assertEqual(self.client.get(URL).data['total'], 2)

    def test_no_stale_or_cross_program_copies_and_moderation(self):
        ref = self.save_bank().data['items'][0]
        shared = self.action(ref, 'share').data
        self.assertEqual(self.create(questions=[self.question(bank=ref)]).status_code, 409)
        InstructorAssignment.objects.create(instructor=self.owner, program=self.other)
        foreign = self.save_bank(self.question(category_id=self.foreign_category.id), program_id=self.other.id).data['items'][0]
        self.assertEqual(self.create(questions=[self.question(), self.question(bank=foreign)]).status_code, 409)
        self.assertFalse(Assessment.objects.exists())
        self.client.force_authenticate(self.admin)
        archived = self.action(shared, 'archive').data
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.action(archived, 'restore').status_code, 403)
        self.assertEqual(self.create(questions=[self.question(bank=archived)]).status_code, 409)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.action(archived, 'restore').status_code, 200)

    def test_student_delivery_never_exposes_the_bank_or_identification_key(self):
        item = self.question(question_type='identification', choices=[], correct_answer='KEY-PRIVATE')
        ref = self.save_bank(item).data['items'][0]
        exam = self.create(questions=[dict(item, bank=ref)], publication_status='published').data['id']
        BatchEnrollment.objects.create(batch=self.batch, student=self.student)
        self.client.force_authenticate(self.student)
        result = self.client.post(f'/api/assessments/{exam}/start/', {}, format='json')
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data['questions'][0]['choices'], [])
        for hidden in ['KEY-PRIVATE', 'bank_question', 'bank_revision', 'is_correct']:
            self.assertNotIn(hidden, str(result.data))

    def test_scope_change_requires_mapping_and_rechecks_at_patch(self):
        original = self.save_bank(self.question(category_id=self.next_category.id)).data['items'][0]
        self.assertEqual(self.create(questions=[self.question(bank=original,category_id=None)]).status_code, 400)
        exam = self.create(questions=[self.question(bank=original)]).data['id']
        url = f'/api/instructor/assessments/{exam}/'
        self.action(original, 'edit', item=self.question(question_text='Replacement'))
        changed = self.client.patch(url, {'title':'Uncommitted', 'question_changes':{
            'add':[self.question(),self.question(bank=original)]}},format='json')
        self.assertEqual(changed.status_code,409)
        assessment = Assessment.objects.get(pk=exam)
        self.assertEqual(assessment.title, 'Program assessment')
        self.assertEqual(assessment.questions.get().bank_revision,1)
        self.assertEqual(assessment.questions.get().skill_category_id,self.category.id)
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.save_bank(assessment_id=exam).status_code,404)

    def test_different_key_warning_is_scoped_and_admin_cannot_edit_shared(self):
        first = self.save_bank().data['items'][0]
        other = self.question(choices=[{'text':'Other','is_correct':True},{'text':'Reviewed record','is_correct':False}])
        self.assertIn('keys differ', str(self.save_bank(other).data))
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.save_bank(other).status_code, 201)
        self.client.force_authenticate(self.owner)
        shared = self.action(first,'share').data
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.action(shared,'edit',item=other).status_code,403)
        self.assertEqual(self.client.get(URL,{'usage':'unused'}).data['total'],1)
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.action(shared,'private').status_code,403)

    def test_independent_grading_and_locked_edits(self):
        source = [self.question(), self.question(question_text='True?', question_type='truefalse',
            choices=[{'text':'True','is_correct':True},{'text':'False','is_correct':False}]),
            self.question(question_text='Name', question_type='identification', choices=[], correct_answer='MiXeD')]
        refs = self.save_bank(*source).data['items']
        result = self.create(questions=[dict(q, bank=r) for q,r in zip(source, refs)], publication_status='published')
        self.assertEqual(result.status_code, 201, result.data)
        assessment = Assessment.objects.get(pk=result.data['id'])
        questions = list(assessment.questions.all())
        self.assertEqual([q.bank_question_id for q in questions], [r['id'] for r in refs])
        snapshot = list(assessment.questions.values_list('question_text','choices__choice_text','choices__is_correct'))
        self.assertEqual(self.action(refs[2], 'edit', item=dict(source[2], correct_answer='Changed')).status_code, 200)
        self.assertEqual(self.action(refs[0], 'archive').status_code, 200)
        self.assertEqual(snapshot, list(assessment.questions.values_list('question_text','choices__choice_text','choices__is_correct')))
        from .scoring import score_submission
        attempt = StudentResponse.objects.create(assessment=assessment, student=self.student)
        score_submission(attempt, [{'question_id': q.id,'selected_choice_id':q.choices.get(is_correct=True).id}
                                   for q in questions[:2]] + [{'question_id': questions[2].id,'text_answer':' mixed '}], [])
        score = SkillScore.objects.get(assessment=assessment)
        self.assertEqual((score.raw_score,score.max_score,score.percentage), (3,3,100))
        url = f'/api/instructor/assessments/{assessment.pk}/'
        self.assertEqual(self.client.patch(url, {'question_changes':{'add':[self.question(bank=refs[1])]}},format='json').status_code,409)
        self.assertNotIn('MiXeD', str(list(ManagementAction.objects.values('metadata'))))
