"""Mocked provider/API browser checks for role-specific sign-in outcomes."""
import json
import os
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect

ARTIFACTS = Path(__file__).parent / 'artifacts/auth-contract'
ARTIFACTS.mkdir(parents=True, exist_ok=True)
BASE = os.environ.get('SKILLBRIDGE_TEST_BASE', 'http://127.0.0.1:5178')
checks, errors = [], []
STUB = "window.google={accounts:{oauth2:{initTokenClient(options){return {requestAccessToken(){options.callback(window.__denyOAuth?{error:'access_denied'}:{access_token:'synthetic-google'});}};}}}};"

with sync_playwright() as p:
    browser = p.chromium.launch(channel='chrome', headless=True)
    try:
        cases = [
            ('Google pending instructor', 'google', 403, 'pending', '/instructor/pending', None),
            ('Google unenrolled student', 'google', 403, 'student_not_enrolled', '/instructor/pending', None),
            ('Google token invalid', 'google', 401, 'Invalid token', None, 'Google token was invalid or expired.'),
            ('Google service unavailable', 'google', 503, 'Google sign-in is temporarily unavailable. Please try again.', None, 'Sign-in is temporarily unavailable. Please try again.'),
            ('Google disabled account', 'google', 403, 'account_disabled', None, 'This account is inactive.'),
            ('Google unverified email', 'google', 403, 'email_unverified', None, 'Verify your DNSC Google email'),
            ('Admin directed to password login', 'google', 403, 'admin_password_required', '/login/password', None),
            ('OAuth denied', 'google-denied', 200, '', None, 'Google sign-in was cancelled or blocked.'),
            ('Password credentials invalid', 'password', 401, 'Invalid credentials.', None, 'Invalid email or password.'),
            ('Password rejects Google-only role', 'password', 403, 'google_required', None, 'Sign in with your DNSC Google account.'),
            ('Password service unavailable', 'password', 503, 'Sign-in is temporarily unavailable.', None, 'Server is unavailable. Check your connection.'),
            ('Password admin succeeds', 'password', 200, '', '/admin/dashboard', None),
            ('Password instructor succeeds', 'password', 200, '', '/instructor/dashboard', None),
            ('Password student with completed setup succeeds', 'password', 200, '', '/student/dashboard', None),
            ('Password student without completed setup succeeds', 'password', 200, '', '/student/setup', None),
        ]
        for name, method, code, message, destination, visible_text in cases:
            context = browser.new_context(viewport={'width': 1280, 'height': 900})
            password_requests = []
            if method == 'google-denied':
                context.add_init_script('window.__denyOAuth=true')

            def route_request(route):
                path = urlparse(route.request.url).path
                if path == '/gsi/client':
                    return route.fulfill(body=STUB, content_type='application/javascript')
                if urlparse(route.request.url).hostname not in ['127.0.0.1', 'localhost']:
                    return route.abort()
                if path in ['/api/auth/google/', '/api/auth/login/']:
                    if path == '/api/auth/login/':
                        password_requests.append(route.request.post_data_json)
                    role = destination.split('/')[1] if code == 200 and destination else 'admin'
                    body = {'error': message} if code != 200 else {'access': 'synthetic-access', 'refresh': 'synthetic-refresh',
                        'user': {'id': 1, 'name': f'Synthetic {role}', 'role': role, 'is_approved': True,
                                 'phone': '' if destination == '/student/setup' else '09000000000'}}
                    return route.fulfill(status=code, json=body)
                if path.startswith('/api/'):
                    return route.fulfill(status=204) if path.endswith('/events/') else route.fulfill(json={})
                return route.continue_()

            context.route('**/*', route_request)
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(BASE + '/login')
            if method == 'password':
                page.get_by_role('link', name='Sign in with email and password').click()
                expect(page).to_have_url(BASE + '/login/password')
                email = 'local@example.invalid'
                page.get_by_label('Sign-in email').fill(email)
                page.get_by_label('Password', exact=True).fill('Synthetic-local-password')
                page.get_by_role('button', name='Sign in', exact=True).click()
            else:
                page.get_by_role('button', name='Continue with DNSC Google Account', exact=True).click()
            if destination:
                expect(page).to_have_url(BASE + destination)
            if visible_text:
                expect(page.get_by_text(visible_text, exact=False)).to_be_visible()
            if method == 'password':
                assert password_requests == [{'email': email, 'password': 'Synthetic-local-password'}]
            if code != 200 or method == 'google-denied':
                assert page.evaluate("localStorage.getItem('sb-token')") is None
            checks.append(name)
            context.close()

        for width in (320, 390, 1280):
            context = browser.new_context(viewport={'width': width, 'height': 800}, reduced_motion='reduce')
            context.route('https://accounts.google.com/gsi/client', lambda route: route.fulfill(body=STUB, content_type='application/javascript'))
            page = context.new_page()
            page.goto(BASE + '/login')
            google = page.get_by_role('button', name='Continue with DNSC Google Account')
            password = page.get_by_role('link', name='Sign in with email and password')
            expect(page.locator('input')).to_have_count(0)
            expect(page.get_by_text('Administrator?', exact=False)).to_have_count(0)
            expect(google).to_be_visible()
            expect(password).to_be_visible()
            assert google.bounding_box()['height'] == password.bounding_box()['height'] >= 48
            assert google.bounding_box()['width'] == password.bounding_box()['width']
            assert page.evaluate('document.documentElement.scrollWidth === innerWidth')
            for control in (google, password):
                resting = control.evaluate('(el) => getComputedStyle(el).backgroundColor')
                control.hover()
                assert control.evaluate('(el) => getComputedStyle(el).backgroundColor') != resting
            page.keyboard.press('Tab')
            expect(google).to_be_focused()
            page.keyboard.press('Tab')
            expect(password).to_be_focused()
            expect(password).to_have_css('outline-style', 'solid')
            page.keyboard.press('Enter')
            expect(page).to_have_url(BASE + '/login/password')
            expect(page.get_by_role('heading', name='Sign in with email and password')).to_be_visible()
            password_field = page.get_by_label('Password', exact=True)
            page.get_by_role('button', name='Show password').click()
            expect(password_field).to_have_attribute('type', 'text')
            page.get_by_role('button', name='Hide password').click()
            expect(password_field).to_have_attribute('type', 'password')
            page.get_by_role('link', name='Back to sign-in options').click()
            expect(page).to_have_url(BASE + '/login')
            page.goto(BASE + '/admin/login')
            expect(page).to_have_url(BASE + '/login/password')
            checks.append(f'{width}px: matching controls, hover, keyboard focus, dedicated page, and legacy redirect')
            context.close()
        assert not errors, errors
    finally:
        (ARTIFACTS / 'results.json').write_text(json.dumps({'checks': checks, 'page_errors': errors,
            'scope': 'Mocked provider/API in installed Chrome; actual Google hosting config remains V05'}, indent=2), encoding='utf-8')
        print(json.dumps({'checks': checks, 'page_errors': errors}, indent=2))
        browser.close()
