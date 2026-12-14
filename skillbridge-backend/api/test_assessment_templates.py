"""Publication, reuse and private version boundaries."""
from rest_framework.test import APITestCase
from . import test_framework_authoring as fixtures
from .models import Assessment, AssessmentTemplate, AssessmentTemplateVersion, Batch, InstructorAssignment

URL = '/api/assessment-templates/'


class TemplateTests(APITestCase):
    setUp = fixtures.FrameworkAuthoringTests.setUp
    create = fixtures.FrameworkAuthoringTests.create
    question = fixtures.FrameworkAuthoringTests.question

    def publish(self, **changes):
        data = dict(title='Web Development', questions=[self.question(question_text=f'Item {i}') for i in range(10)],
                    publication_status='published')
        result = self.create(**{**data, **changes})
        self.assertEqual(result.status_code, 201, result.data)
        return Assessment.objects.get(pk=result.data['id'])

    def detail(self, template, revision=1, action=None, **fields):
        method = self.client.patch if action else self.client.post
        return method(f'{URL}{template.pk}/', dict(revision=revision, action=action, **fields), format='json')

    def test_whole_assessment_not_drafts_no_keys_in_search(self):
        self.create()
        self.assertFalse(AssessmentTemplate.objects.exists())
        exam = self.publish()
        template = exam.bank_version.template
        result = self.client.get(URL, {'search':'Web'}).data
        self.assertEqual(result['total'],1)
        self.assertEqual(result['items'][0]['question_count'],10)
        self.assertNotIn('choices',str(result))
        self.assertEqual(len(self.detail(template).data['questions']),10)
        for actor in [self.admin, self.peer]:
            self.client.force_authenticate(actor)
            self.assertEqual(self.client.get(URL).data['total'],0)
            self.assertEqual(self.detail(template).status_code,404)
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.get(URL).status_code,403)
        self.assertEqual(self.detail(template).status_code,403)

    def test_republish_unchanged_keeps_version_change_adds_history(self):
        first = self.publish()
        source = {'id':first.bank_version.template_id, 'revision':1}
        again = self.publish(template=source)
        self.assertEqual(first.bank_version, again.bank_version)
        updated = self.publish(template=source,questions=[self.question()])
        self.assertEqual(updated.bank_version.revision,2)
        self.assertEqual(AssessmentTemplate.objects.count(),1)
        self.assertEqual(first.questions.count(),10)
        self.assertEqual(self.detail(first.bank_version.template).data['question_count'],10)
        self.assertEqual(self.publish(template=source).bank_version, first.bank_version)
        self.assertEqual(AssessmentTemplateVersion.objects.count(),2)

    def test_shared_version_stays_pinned_and_peer_edits_fork(self):
        first = self.publish()
        original = first.bank_version.template
        self.assertEqual(self.detail(original,action='share').status_code,200)
        source = {'id': original.pk, 'revision':1}
        self.publish(template=source, questions=[self.question(question_text='New private key')])
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.client.get(URL).data['items'][0]['revision'],1)
        self.assertEqual(self.detail(original,2).status_code,409)
        self.assertEqual(self.detail(original,action='edit').status_code,403)
        batch = Batch.objects.create(name='Next term',institute=self.institute,program=self.program,instructor=self.peer)
        self.assertEqual(self.publish(template=source,batch_id=batch.pk).bank_version,first.bank_version)
        other = self.publish(template=source, batch_id=batch.pk, questions=[self.question()])
        self.assertEqual(other.bank_version.template.creator,self.peer)
        self.assertEqual(other.bank_version.template.shared_revision,0)
        self.assertNotEqual(original.pk,other.bank_version.template_id)
        InstructorAssignment.objects.filter(instructor=self.peer).update(is_active=False)
        self.assertEqual(self.client.get(URL).data['total'],0)

    def test_direct_edit_keeps_old_answers_and_rejects_stale_edit(self):
        from .competencies import current_framework, framework_payload
        original = self.publish()
        t = original.bank_version.template
        payload = dict(title='Web Development',duration_minutes=45,framework_id=self.framework.pk,
            framework_digest=framework_payload(current_framework(self.owner,self.program,self.framework.pk),self.owner)['digest'],
            questions=[self.question(question_type='identification',correct_answer='Keep Case',choices=[])])
        result = self.detail(t,action='edit',**payload)
        self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(self.detail(t,2).data['questions'][0]['choices'][0]['text'],'Keep Case')
        self.assertEqual(self.detail(t,action='edit',**dict(payload,title='Stale')).status_code,409)
        self.assertEqual(original.questions.count(),10)
        self.assertEqual(Assessment.objects.count(),1)
        self.assertEqual(self.detail(t,2,'archive').status_code,200)
        self.assertEqual(self.client.get(URL).data['total'],0)
        self.assertEqual(self.detail(t,2,'restore').status_code,200)

    def test_same_title_unrelated_assessments_and_visibility_counts(self):
        first = self.publish()
        second = self.publish()
        self.assertNotEqual(first.bank_version.template_id, second.bank_version.template_id)
        self.assertEqual(self.client.get(URL,{'count_only':'1'}).data,{'pagination':{'count':2}})
        self.detail(first.bank_version.template,action='share')
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.client.get(URL,{'count_only':'1'}).data,{'pagination':{'count':1}})
        self.assertEqual(self.client.get(URL,{'scope':'private','count_only':'1'}).data,{'pagination':{'count':0}})
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.detail(first.bank_version.template,action='archive').status_code,200)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.detail(first.bank_version.template,action='restore').status_code,403)

    def test_staged_reference_denies_legacy_and_unshared_use(self):
        first = self.publish()
        t = first.bank_version.template
        source = {'id':t.pk,'revision':1}
        legacy = self.create(batch_id=self.legacy.id,framework_id=None,template=source,
                             questions=[self.question(category_id=None,category='Legacy')])
        self.assertEqual(legacy.status_code,400)
        self.detail(t,action='share')
        self.detail(t,action='private')
        self.client.force_authenticate(self.peer)
        denied = self.create(batch_id=None,template=source)
        self.assertEqual(denied.status_code,404)
        self.assertEqual(Assessment.objects.count(),1)

    def test_draft_patch_and_group_publication_retries(self):
        first,second = [self.create().data['id'] for _ in range(2)]
        url=f'/api/instructor/assessments/{first}/'
        self.assertEqual(self.client.patch(url,{'publication_status':'published'},format='json').status_code,200)
        self.assertEqual(AssessmentTemplate.objects.count(),1)
        release=f'/api/instructor/batches/{self.batch.pk}/publish-assessments/'
        for _ in range(2):
            self.assertEqual(self.client.post(release,{'assessment_ids':[first,second]},format='json').status_code,200)
        self.assertEqual(AssessmentTemplateVersion.objects.count(),2)
