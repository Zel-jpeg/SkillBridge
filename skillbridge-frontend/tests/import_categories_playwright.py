"""Local Chrome regression for program import, with all HTTP API responses intercepted."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


base = os.environ.get('SKILLBRIDGE_TEST_BASE', 'http://127.0.0.1:5199')
file = Path(__file__).resolve().parents[2] / 'outputs/ibpa-practice-assessments-20261111/Template exports/Social Work Assessment 1 - Intake, Documentation and Referral.xlsx'
names = ['Client intake and listening', 'Case documentation', 'Community resources and referral', 'Professional boundaries and supervision']
categories = [dict(id=i, name=name, description='Demo definition', tags=[], framework_id=3) for i, name in enumerate(names, 5)]
user = dict(id=1, role='instructor', name='Demo author', is_approved=True)
program = dict(id=2, institute_id=1, code='BSSW', name='Social Work', institute_name='Demo institute',
               institute_code='DEMO', is_active=True)
framework = dict(id=3, program_id=2, version=1, program=program, name='Practice skills', description='',
                 is_active=True, locked=True, can_edit=False, can_manage=True, category_count=4, digest='a'*64)
batch = dict(id=1, name='Practice Batch', status='active', instructor_id=1, instructor_name='Demo author',
             framework_id=3, program_id=2, institute_id=1, program_name='Social Work', program_code='BSSW')


def fixture_upload():
    if file.is_file():
        return file
    labels = [name for name in names[:3] for _ in range(10)]
    csv = 'Question,Type,Correct,Category\n' + ''.join(
        f'Practice question {i},truefalse,False,{label}\n' for i, label in enumerate(labels))
    return {'name': 'practice.csv', 'mimeType': 'text/csv', 'buffer': csv.encode()}


def check(browser, scenario):
    catalog = [dict(item) for item in categories]
    version = dict(framework)
    cohort = dict(batch)
    shared = dict(id=44, name='Referral planning', description='Choose a referral plan.',
                  tags=['Plan', 'Service directory', 'Community resources', 'Referral documentation', 'X' * 80])
    if scenario == 'reuse':
        version['locked'] = False
        cohort['framework_id'] = None
    if scenario == 'spacing':
        catalog[0]['name'] = 'Client intake  and listening'
    writes, errors, lookups = [], [], []

    def route(r):
        url = urlsplit(r.request.url)
        if url.hostname not in ('127.0.0.1', 'localhost'):
            return r.abort()
        path = url.path
        if not path.startswith('/api/'):
            return r.continue_()
        if path.endswith('/events/'):
            return r.fulfill(status=204)
        if path == '/api/realtime/session/':
            return r.fulfill(status=503, json={})
        if path == '/api/management/analytics/':
            return r.fulfill(json=dict(role='instructor', view='overview', generated_at='2026-12-13T00:00:00Z',
                scope=dict(batch_ids=[]), options=dict(batches=[]), dashboard_attention={}, students=[], skills=[],
                summary=dict(students=0, required_complete=0, approved=0, unplaced=0, awaiting_review=0,
                             needs_followup=0, slots_remaining=0)))
        if path == '/api/instructor/assessments/' and r.request.method == 'POST':
            writes.append(r.request.post_data_json)
            return r.fulfill(status=201, json={'id': 8, 'title': 'Practice'})
        if path == '/api/management/institutes/1/skills/':
            return r.fulfill(json=[shared])
        if path == '/api/management/programs/2/frameworks/reuse/':
            assert r.request.post_data_json == dict(institute_id=1, framework_id=3,
                                                    expected_digest='a'*64, skills=[shared])
            catalog.append(dict(shared, id=15, framework_id=3))
            version.update(category_count=len(catalog), digest='c'*64)
            return r.fulfill(status=201, json=dict(framework=version, category_map={}))
        if path.endswith('/authoring/'):
            return r.fulfill(json=dict(framework=version, categories=catalog))
        if path.endswith('/frameworks/'):
            return r.fulfill(json=dict(results=[version], count=1, page=1, page_size=8))
        if path.endswith('/assist/category/'):
            body = r.request.post_data_json
            assert set(body) == {'question_texts'}
            lookups.append(body['question_texts'])
            primary = dict(id=5, name=names[0], similarity=0.6)
            second = dict(id=6, name=names[1], similarity=0.59)
            results = [dict(status='matched', suggested_category=primary, candidates=[primary]),
                       dict(status='ambiguous', suggested_category=None, candidates=[primary, second])]
            return r.fulfill(json=dict(results=results, method='saved-framework-tfidf-v1', framework_id=3,
                                       framework_digest=('b' if len(lookups) == 1 else 'a')*64))
        assert r.request.method == 'GET', path
        return r.fulfill(json={'/api/auth/me/': user, '/api/instructor/batches/': [cohort],
                               '/api/management/competency-programs/2/': program,
                               '/api/notifications/': dict(results=[], unread=0, count=0, through=None)}.get(path, []))

    ctx = browser.new_context(viewport={'width': 375 if scenario == 'advice' else 1440, 'height': 950})
    storage = {'sb-token': 'synthetic', 'sb-role': 'instructor', 'sb-user': json.dumps(user)}
    ctx.add_init_script('for(const [k,v] of Object.entries(' + json.dumps(storage) + ')) localStorage.setItem(k,v)')
    ctx.route('**/*', route)
    page = ctx.new_page()
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.set_default_timeout(15000)
    try:
        page.goto(base + '/instructor/assessment/create' + ('' if scenario == 'late' else '?batch_id=1'),
                  wait_until='networkidle', timeout=75000)
        page.get_by_role('button', name='Upload file', exact=True).click()
        panel = page.get_by_role('region', name='Import questions', exact=True)
        panel.get_by_role('button', name='Excel / CSV').click()
        upload = panel.get_by_label('Question import file')
        if scenario == 'reuse':
            upload.set_input_files({'name': 'reuse.csv', 'mimeType': 'text/csv', 'buffer':
                b'Question,Type,Correct,Category\nChoose a referral plan,truefalse,True,Referral planning'})
            panel.get_by_role('button', name='Add 1 question to draft').click()
            trigger = page.get_by_role('button', name='Reuse institute skills')
            trigger.press('Enter')
            picker = page.get_by_role('dialog', name='Reuse institute skills')
            page.set_viewport_size({'width': 375, 'height': 760})
            expect(picker.get_by_role('listitem')).to_have_text(shared['tags'])
            assert picker.evaluate('el => el.scrollWidth <= el.clientWidth')
            assert picker.get_by_role('listitem').evaluate_all('tags => tags.every(t => t.scrollWidth <= t.clientWidth)')
            picker.get_by_role('checkbox', name=shared['name']).check()
            picker.get_by_role('button', name='Review 1 skill').click()
            review = page.get_by_role('dialog', name='Review program copies')
            expect(review.get_by_role('listitem')).to_have_text(shared['tags'])
            assert len(catalog) == 4
            page.get_by_role('button', name='Copy to program').click()
            expect(page.get_by_text(shared['name'], exact=True).first).to_be_visible()
            for action in ('Add from bank', 'Save to bank'):
                expect(page.get_by_role('button', name=action, exact=True)).to_be_visible()
        elif scenario == 'advice':
            upload.set_input_files({'name': 'review.csv', 'mimeType': 'text/csv', 'buffer':
                b'Question,Type,Correct,Category\nExplain client intake,identification,Private key,\nExplain case records,truefalse,True,Other'})
            panel.get_by_role('button', name='Retry suggestions').click()
            expect(panel.get_by_text('Multiple matches', exact=True)).to_be_visible()
            expect(panel.get_by_text('2 unmapped', exact=False)).to_be_visible()
            assert lookups == [['Explain client intake', 'Explain case records']] * 2
            assert panel.evaluate('el => el.scrollWidth <= el.clientWidth')
            panel.get_by_role('button', name='Use ' + names[0]).press('Enter')
            expect(panel.get_by_text('1 unmapped', exact=False)).to_be_visible()
            panel.get_by_role('button', name='Undo category change').click()
            panel.get_by_role('button', name='Accept 1 selected suggestion on this page').click()
            panel.get_by_role('button', name='Add 2 questions to draft').click()
        else:
            upload.set_input_files(fixture_upload())
            expect(panel.get_by_text('30 reviewed · 30 valid', exact=False)).to_be_visible()
            panel.get_by_role('button', name='Add 30 questions to draft').click()
            if scenario == 'late':
                page.get_by_label('Assign to batch').select_option('1')
            expect(page.get_by_text(catalog[0]['name'], exact=True).first).to_be_visible()
        page.get_by_placeholder('e.g. OJT Skills Assessment 2026–2027').fill('Practice')
        page.get_by_placeholder('e.g. 60', exact=True).fill('30')
        page.get_by_role('button', name='Save draft', exact=True).click()
        expect(page.get_by_role('heading', name='Assessment saved as a draft!')).to_be_visible()
        questions = writes[0]['questions']
        expected = [5, None] if scenario == 'advice' else [i for i in (5, 6, 7) for _ in range(10)]
        labels = ['', 'Other'] if scenario == 'advice' else [name for name in names[:3] for _ in range(10)]
        if scenario == 'reuse':
            expected, labels = [15], [shared['name']]
        assert [q['category_id'] for q in questions] == expected
        assert [q['source_category'] for q in questions] == labels
        assert not errors, errors
        print('PASS', scenario, len(questions), flush=True)
    finally:
        ctx.close()


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=True)
        try:
            for variant in ('reuse', 'advice', 'late', 'spacing', 'exact'):
                check(browser, variant)
        finally:
            browser.close()
