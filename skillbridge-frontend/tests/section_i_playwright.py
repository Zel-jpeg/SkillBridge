"""Synthetic browser regression for restricted login, announcement preview and inbox read state."""
import json
import os
import re
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


BASE = os.environ.get('SKILLBRIDGE_TEST_BASE', 'http://127.0.0.1:5379')


class Fixture:
    def __init__(self, browser, width):
        self.context = browser.new_context(viewport={'width': width, 'height': 850})
        self.requests = []
        self.fail_write = self.fail_preview = False
        self.during_open = None
        self.preview = self.published = False
        self.announcement = {'id': 2, 'title': 'Synthetic OJT briefing', 'message': 'Bring the signed placement form.',
                             'publisher': 'Synthetic Coordinator', 'published_at': '2026-12-01T00:00:00Z'}
        self.notice = {
            'id': 1, 'title': 'Synthetic placement reminder', 'message': 'Check your OJT record.',
            'kind': 'placement', 'destination': '', 'notified_at': '2026-12-01T00:00:00Z',
            'read_at': None, 'first_opened_at': None,
        }
        self.context.route('**/*', self.route)
        self.page = self.context.new_page()
        self.page.set_default_navigation_timeout(90000)

    def route(self, route):
        path = urlsplit(route.request.url)
        if path.hostname not in ('localhost', '127.0.0.1'):
            return route.abort()
        if not path.path.startswith('/api/'):
            return route.continue_()
        method = route.request.method
        if method == 'POST':
            self.requests.append((path.path, route.request.post_data_json))
        if path.path == '/api/auth/login/':
            return route.fulfill(json={'password_change_token': 'synthetic-restricted-token'})
        if path.path == '/api/auth/account-action/':
            if route.request.post_data_json.get('token') == 'synthetic-expired-reset':
                return route.fulfill(status=400, json={'token': 'This link has expired or has already been used. Request a new one.'})
            if route.request.post_data_json.get('mode') == 'verify':
                return route.fulfill(json={'message': 'Email verified. You can now continue to sign in.'})
            return route.fulfill(json={'message': 'Password updated. Sign in with your new password.'})
        if path.path == '/api/auth/forgot-password/':
            return route.fulfill(json={'message': 'If this account supports password reset, SkillBridge will send instructions.'})
        if path.path == '/api/notifications/1/read-state/':
            if self.fail_write:
                self.fail_write = False
                return route.fulfill(status=503, json={})
            if self.during_open:
                self.during_open()
                self.during_open = None
            action = route.request.post_data_json['action']
            self.notice['read_at'] = None if action == 'unread' else '2026-12-01T01:00:00Z'
            if action == 'open':
                self.notice['first_opened_at'] = '2026-12-01T01:00:00Z'
            return route.fulfill(json=self.notice)
        if path.path == '/api/notifications/':
            if self.fail_preview and 'limit=8' in path.query:
                self.fail_preview = False
                return route.fulfill(status=503, json={})
            unread = self.notice['read_at'] is None
            view = parse_qs(path.query).get('view', ['all'])[0]
            rows = [self.notice] if view == 'all' or unread else []
            return route.fulfill(json={'count': len(rows), 'page': 1, 'page_size': 20,
                                       'unread': int(unread), 'through': 1, 'results': rows})
        if path.path == '/api/announcements/2/':
            return route.fulfill(json=self.announcement)
        if path.path == '/api/announcements/':
            query = parse_qs(path.query)
            if method == 'POST':
                payload = route.request.post_data_json
                if payload['preview']:
                    assert payload['batch_ids'] == [10]
                    self.preview = True
                    return route.fulfill(json={'audience': 'BSIT cohort', 'recipient_count': 2})
                assert self.preview and payload['confirm']
                self.published = True
                return route.fulfill(status=201, json={'id': 1})
            if query.get('view') == ['options']:
                return route.fulfill(json={'batches': [{'id': 10, 'name': 'BSIT cohort'}], 'programs': []})
            return route.fulfill(json={'count': 1, 'page': 1, 'page_size': 12, 'results': [self.announcement]})
        if path.path.endswith('/events/'):
            return route.fulfill(status=204)
        if path.path == '/api/auth/me/':
            return route.fulfill(json={'id': 2, 'role': 'instructor', 'name': 'Synthetic Staff', 'is_approved': True})
        if path.path == '/api/management/analytics/':
            return route.fulfill(json={
                'view': 'overview', 'role': 'instructor', 'generated_at': '2026-12-01T00:00:00Z',
                'summary': {'students': 1, 'required_complete': 1, 'approved': 0, 'unplaced': 1,
                            'awaiting_review': 1, 'needs_followup': 0, 'slots_remaining': 1},
                'scope': {'batch_ids': [10]}, 'options': {'batches': []},
                'dashboard_attention': {}, 'students': [], 'skills': [],
            })
        if path.path == '/api/instructor/batches/':
            return route.fulfill(json=[{'id': 10, 'name': 'BSIT cohort', 'status': 'active'}])
        if path.path == '/api/activity/':
            query = parse_qs(path.query)
            rows = [{'id': 1, 'description': 'Completed Assessment 1', 'actor_name': 'Student Example',
                     'student_name': 'Student Example', 'actor_role': 'student', 'batch_id': 10,
                     'status': 'success', 'created_at': '2026-12-01T00:00:00Z'}] if query.get('view') == ['my-students'] else []
            return route.fulfill(json={'count': len(rows), 'page': 1, 'page_size': 20, 'results': rows})
        return route.fulfill(json=[])

    def seed_instructor(self):
        identity = {'id': 2, 'role': 'instructor', 'name': 'Synthetic Staff', 'is_approved': True}
        self.page.evaluate("""user => {
          localStorage.setItem('sb-token', 'synthetic-access');
          localStorage.setItem('sb-role', 'instructor');
          localStorage.setItem('sb-user', JSON.stringify(user));
        }""", identity)


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel='chrome', headless=True)
    for width in (375, 1440):
        fixture = Fixture(browser, width)
        page = fixture.page
        page.goto(BASE + '/login')
        page.get_by_role('link', name='Sign in with email and password').click()
        expect(page).to_have_url(re.compile(r'/login/password$'))
        page.get_by_label('Sign-in email').fill('student@dnsc.edu.ph')
        page.get_by_label('Password', exact=True).fill('Synthetic!Temporary123')
        page.get_by_role('button', name='Sign in', exact=True).click()
        expect(page.get_by_role('heading', name='Choose your permanent password')).to_be_visible()
        assert page.evaluate("localStorage.getItem('sb-token')") is None
        new_password = page.get_by_label('New password', exact=True)
        rules = page.locator('#new-password-rule')
        expect(new_password).to_have_attribute('aria-describedby', 'new-password-rule')
        expect(rules.get_by_role('status')).to_have_text('0 of 5 password requirements met.')
        for typed, satisfied in [('a', 1), ('A', 2), ('1', 3), ('!', 4), ('bcde', 5)]:
            new_password.press_sequentially(typed)
            expect(rules.locator('li[data-met="true"]')).to_have_count(satisfied)
        new_password.press('Backspace')
        expect(rules.get_by_text('At least 8 characters', exact=False)).to_contain_text('still needed')
        new_password.fill('Synthetic!New123')
        page.get_by_label('Confirm new password', exact=True).fill('Synthetic!New123')
        page.get_by_role('button', name='Save password').click()
        expect(page.get_by_text('Password updated. Sign in with your new password.')).to_be_visible()
        assert dict(fixture.requests)['/api/auth/account-action/']['mode'] == 'first-password'

        page.get_by_role('link', name='Go to sign-in').click()
        expect(page).to_have_url(re.compile(r'/login/password$'))
        page.goto(BASE + '/account-action#mode=reset&token=synthetic-expired-reset')
        page.get_by_label('New password', exact=True).fill('Synthetic!New123')
        page.get_by_label('Confirm new password', exact=True).fill('Synthetic!New123')
        page.get_by_role('button', name='Save password').click()
        expect(page.get_by_role('alert')).to_contain_text('This link has expired or has already been used.')
        expect(page.get_by_role('heading', name='This link can’t be used')).to_be_focused()
        expect(page.get_by_label('New password', exact=True)).to_have_count(0)
        page.get_by_role('link', name='Request another reset link').click()
        expect(page).to_have_url(re.compile(r'/forgot-password$'))
        page.get_by_label('Sign-in email').fill('administrator@example.invalid')
        page.get_by_role('button', name='Send reset instructions').click()
        expect(page.get_by_role('status')).to_contain_text('If this account supports password reset')
        expect(page.get_by_role('heading', name='Check your recovery inbox')).to_be_visible()
        page.goto(BASE + '/account-action#mode=reset&token=synthetic-valid-reset')
        new_password.fill('Synthetic123 ')
        expect(rules.get_by_text('One special character', exact=False)).to_contain_text('still needed')
        new_password.fill('Synthetic!New123')
        expect(rules.get_by_role('status')).to_have_text('5 of 5 password requirements met.')
        page.get_by_role('button', name='Show new password', exact=True).click()
        expect(page.get_by_label('New password', exact=True)).to_have_attribute('type', 'text')
        page.get_by_role('button', name='Hide new password', exact=True).click()
        page.get_by_label('Confirm new password', exact=True).fill('Synthetic!Mismatch123')
        page.get_by_role('button', name='Save password').click()
        expect(page.get_by_role('alert')).to_contain_text('Passwords must match.')
        page.get_by_label('Confirm new password', exact=True).fill('Synthetic!New123')
        page.get_by_role('button', name='Save password').click()
        expect(page.get_by_role('heading', name='Password reset complete')).to_be_visible()
        expect(page.get_by_role('status')).to_contain_text('Password reset complete.')
        page.goto(BASE + '/account-action#mode=verify&token=synthetic-verification')
        page.get_by_role('button', name='Verify email', exact=True).click()
        expect(page.get_by_role('heading', name='Email verified')).to_be_visible()
        expect(page.get_by_role('status').filter(has_text='Email verified.')).to_be_visible()

        fixture.seed_instructor()
        page.goto(BASE + '/instructor/announcements')
        page.get_by_role('button', name='New announcement').click()
        page.get_by_label('Title', exact=True).fill('Local announcement')
        page.get_by_label('Message', exact=True).fill('Synthetic audience preview')
        page.get_by_label('BSIT cohort').check()
        expect(page.get_by_role('button', name='Publish announcement')).to_have_count(0)
        page.get_by_role('button', name='Preview audience').click()
        expect(page.get_by_text('BSIT cohort · 2 recipients at publication')).to_be_visible()
        page.get_by_role('button', name='Publish announcement').click()
        expect(page.get_by_role('heading', name='New announcement')).to_have_count(0)
        assert fixture.published
        page.get_by_role('button', name='Synthetic OJT briefing').click()
        announcement = page.get_by_role('dialog', name='Synthetic OJT briefing')
        expect(announcement.get_by_text('Bring the signed placement form.')).to_be_visible()
        expect(announcement.get_by_text('Published by Synthetic Coordinator')).to_be_visible()
        announcement.get_by_role('button', name='Close', exact=True).click()
        page.goto(BASE + '/instructor/announcements?notice=2')
        expect(announcement).to_be_visible()
        page.keyboard.press('Escape')
        expect(page).to_have_url(re.compile(r'/announcements$'))

        page.goto(BASE + '/instructor/notifications')
        bell = page.get_by_role('button', name=re.compile(r'Open notifications'))
        expect(bell).to_have_accessible_name('Open notifications, 1 unread, 1 unread reminder in this browser')
        bell.click()
        panel = page.get_by_role('region', name='Notifications', exact=True)
        mark_read = panel.get_by_role('button', name='Mark as read – Synthetic placement reminder')
        for _ in range(4):
            page.keyboard.press('Tab')
        expect(mark_read).to_be_focused()
        expect(mark_read).to_have_css('outline-style', 'solid')
        mark_read.press('Enter')
        expect(bell).to_have_accessible_name(re.compile(r'Open notifications, 0 unread, 1 unread reminder'))
        expect(bell).to_have_attribute('aria-expanded', 'true')
        assert fixture.notice['first_opened_at'] is None
        panel.get_by_role('button', name='Mark as unread – Synthetic placement reminder').click()
        expect(bell).to_have_accessible_name(re.compile(r'Open notifications, 1 unread, 1 unread reminder'))
        panel.get_by_role('button', name='Mark as read – Placement review').click()
        expect(bell).to_have_accessible_name(re.compile(r'Open notifications, 1 unread'))
        page.keyboard.press('Escape')
        expect(bell).to_be_focused()
        expect(page.get_by_role('button', name=re.compile(r'Open notifications, 1 unread'))).to_be_visible()
        page.get_by_role('button', name='Synthetic placement reminder').click()
        notice = page.get_by_role('dialog', name='Synthetic placement reminder')
        expect(notice.get_by_text(re.compile('First opened'))).to_be_visible()
        expect(notice.get_by_text('Check your OJT record.')).to_be_visible()
        notice.get_by_role('button', name='Close', exact=True).click()
        expect(page.get_by_role('button', name=re.compile(r'Open notifications, 0 unread'))).to_be_visible()
        page.get_by_role('button', name='Mark unread').click()
        expect(page.get_by_role('button', name=re.compile(r'Open notifications, 1 unread'))).to_be_visible()
        assert fixture.notice['first_opened_at'] is not None
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')

        page.goto(BASE + '/instructor/activity')
        expect(bell).to_have_accessible_name(re.compile(r'Open notifications, 1 unread'))
        bell.click()
        panel.get_by_role('button', name='Mark as unread – Placement review').click()
        expect(bell).to_have_accessible_name(re.compile(r'Open notifications, 1 unread, 1 unread reminder'))
        page.keyboard.press('Escape')
        expect(page.get_by_role('button', name='My Activity')).to_have_attribute('aria-pressed', 'true')
        page.get_by_role('button', name='My Students').click()
        expect(page.get_by_text('Completed Assessment 1', exact=True).filter(visible=True)).to_be_visible()
        expect(page.locator('time[title$="(Manila)"]:visible')).to_be_visible()
        with page.expect_response(lambda response: '/api/activity/' in response.url and 'batch=10' in response.url):
            page.get_by_label('Batch', exact=True).select_option('10')
        toolbar = page.get_by_role('region', name='Activity filters')
        heights = [locator.bounding_box()['height'] for locator in [toolbar.get_by_role('search'),
                    toolbar.get_by_role('combobox'), *toolbar.get_by_role('button', name=re.compile('Date range|More filters')).all()]]
        assert heights == [44] * 4, heights
        search = page.get_by_role('searchbox', name='Search')
        search.fill('Student Example')
        with page.expect_response(lambda response: '/api/activity/' in response.url and 'q=Student+Example' in response.url):
            search.press('Enter')
        page.get_by_role('button', name='More filters', exact=True).click()
        activity_filters = page.get_by_role('dialog', name='More activity filters')
        activity_filters.get_by_text('Assessments', exact=True).click()
        with page.expect_response(lambda response: '/api/activity/' in response.url and 'module=assessment' in response.url):
            activity_filters.get_by_role('button', name='Apply filters').click()
        expect(page.get_by_role('button', name='Remove Activity category filter')).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        fixture.notice.update(title=fixture.announcement['title'], kind='announcement', message='',
                              destination='/instructor/announcements?notice=2')
        page.evaluate("async () => (await import('/src/hooks/useApi.js')).invalidateCache('/api/notifications/?limit=8')")
        bell.click()
        panel.get_by_role('button', name=re.compile('^Synthetic OJT briefing')).click()
        expect(announcement.get_by_text('Bring the signed placement form.')).to_be_visible()
        expect(page).to_have_url(re.compile(r'/instructor/activity$'))
        page.keyboard.press('Escape')
        expect(bell).to_be_focused()
        # Delay an open and immediately retry. Exactly one POST may reach the API.
        page.goto(BASE + '/instructor/notifications')
        expect(page.get_by_text('0 unread', exact=True)).to_be_visible()
        write = '**/api/notifications/1/read-state/'
        opener = page.get_by_role('button', name=fixture.announcement['title'], exact=True)
        def delayed_open():
            page.keyboard.press('Escape')
            expect(opener).to_be_disabled()
            opener.evaluate('(button) => button.click()')
        fixture.during_open = delayed_open
        start = len(fixture.requests)
        with page.expect_response(write):
            opener.click()
        expect(opener).to_be_enabled()
        assert sum(path.endswith('/read-state/') for path, _ in fixture.requests[start:]) == 1

        # Failed writes leave the actual state visible, with a recovery action.
        fixture.fail_write = True
        page.get_by_role('button', name='Mark unread').click()
        expect(page.get_by_text('Notification status could not update. Please try again.')).to_be_visible()
        expect(bell).to_have_accessible_name(re.compile('Open notifications, 0 unread'))
        fixture.fail_preview = True
        page.evaluate("async () => (await import('/src/hooks/useApi.js')).invalidateCache('/api/notifications/')")
        bell.click()
        retry = panel.get_by_role('button', name='Retry notifications')
        retry.click()
        expect(retry).to_have_count(0)
        page.keyboard.press('Escape')
        fixture.announcement['notification_id'] = 1
        page.evaluate("async () => (await import('/src/hooks/useApi.js')).invalidateCache('/api/announcements/2/')")
        page.goto(BASE + '/instructor/notifications')
        page.get_by_role('button', name='Mark unread').click()
        expect(bell).to_have_accessible_name(re.compile('Open notifications, 1 unread'))
        page.goto(BASE + '/instructor/announcements?notice=2')
        expect(announcement).to_be_visible()
        expect(bell).to_have_accessible_name(re.compile('Open notifications, 0 unread'))
        page.keyboard.press('Escape')
        fixture.context.close()
    browser.close()
print(json.dumps({'widths': [375, 1440], 'checks': ['restricted login', 'live password requirements on setup and reset', 'expired reset feedback and recovery form',
    'announcement preview/publish', 'history open/unread', 'bell read/unread and keyboard focus',
    'activity scope and filters']}))
