"""Public recovery guidance and reset requests using a mocked API."""
import json
import os
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect

ARTIFACTS = Path(__file__).parent / 'artifacts/recovery-help'
ARTIFACTS.mkdir(parents=True, exist_ok=True)
BASE = os.environ.get('SKILLBRIDGE_TEST_BASE', 'http://127.0.0.1:5178')
RESET_MESSAGE = 'If the account supports password reset, we’ll send instructions to the verified inbox.'
checks, writes = [], []
with sync_playwright() as p:
    browser = p.chromium.launch(channel='chrome', headless=True)
    context = browser.new_context(viewport={'width': 390, 'height': 844})
    def route_request(route):
        parsed = urlparse(route.request.url)
        if parsed.path.startswith('/api/'):
            writes.append((route.request.method, parsed.path))
            if parsed.path == '/api/auth/forgot-password/':
                return route.fulfill(json={'message': RESET_MESSAGE})
            return route.fulfill(status=429, json={'error': 'Too many login attempts. Please wait a minute and try again.'})
        if parsed.hostname not in ['127.0.0.1', 'localhost']:
            return route.abort()
        return route.continue_()
    context.route('**/*', route_request)
    page = context.new_page()
    try:
        page.goto(BASE + '/login/password')
        page.get_by_role('link', name='Forgot password?', exact=True).click()
        expect(page).to_have_url(BASE + '/forgot-password')
        expect(page.get_by_text('use the DNSC account recovery process', exact=False)).to_be_visible()
        expect(page.get_by_text('contact your coordinator or system administrator', exact=False)).to_be_visible()
        page.get_by_role('button', name='Send reset instructions').click()
        assert not writes
        for email in ['known-synthetic@example.invalid', 'unknown-synthetic@example.invalid']:
            page.goto(BASE + '/forgot-password')
            page.get_by_label('Sign-in email').fill(email)
            page.get_by_role('button', name='Send reset instructions').click()
            expect(page.get_by_role('status').filter(has_text=RESET_MESSAGE)).to_be_visible()
            expect(page.get_by_text('check Spam or Junk. If you deleted it, check Trash.', exact=False)).to_be_visible()
            page.get_by_role('link', name='Go to sign-in').click()
            expect(page).to_have_url(BASE + '/login/password')
        checks.append('Recovery sends nothing before valid submission and displays the same generic mocked response')
        page.get_by_label('Sign-in email').fill('synthetic@example.invalid')
        page.locator('input[type="password"]').fill('Synthetic-local-password')
        page.get_by_role('button', name='Sign in', exact=True).click()
        expect(page.get_by_text('Too many login attempts. Please wait a minute and try again.', exact=True)).to_be_visible()
        expect(page.get_by_role('button', name='Sign in', exact=True)).to_be_enabled()
        checks.append('Rate-limited login shows actionable message and clears loading; recovery help still available')
        page.screenshot(path=str(ARTIFACTS / 'password-mobile.png'), full_page=True)
        page.goto(BASE + '/login')
        page.get_by_role('button', name='Need help signing in?', exact=True).click()
        help_content = page.locator('#sign-in-help')
        expect(help_content).to_contain_text('contact your college IT support')
        expect(help_content).to_contain_text('Contact your instructor or OJT coordinator')
        assert writes == [('POST', '/api/auth/forgot-password/')] * 2 + [('POST', '/api/auth/login/')]
        checks.append('Google password recovery and SkillBridge enrollment/access review are distinguished without provider requests')
        page.screenshot(path=str(ARTIFACTS / 'google-mobile.png'), full_page=True)
    finally:
        (ARTIFACTS / 'results.json').write_text(json.dumps({'checks': checks, 'requests': writes}, indent=2), encoding='utf-8')
        print(json.dumps({'checks': checks, 'requests': writes}, indent=2))
        browser.close()
