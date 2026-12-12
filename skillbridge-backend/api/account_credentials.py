"""Password onboarding, verification, and account-specific recovery."""

import base64
import hashlib
import json
import re
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as PasswordValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .email_templates import render_skillbridge_email
from .models import AccountChallenge, BatchEnrollment, EmailNotice, User


VERIFY_LIFETIME = timedelta(hours=24)
FIRST_LOGIN_LIFETIME = timedelta(minutes=10)
RESET_LIFETIME = timedelta(minutes=30)
SECRET_MAIL = 'private-account:'
MANUAL_INVITATION_SUBJECT = 'Verify your SkillBridge account'
PASSWORD_RULE = 'Use at least 8 characters with a lowercase letter, uppercase letter, number, and special character.'
PUBLIC_ERROR = 'This link has expired or has already been used. Request a new one.'
TOKEN_FORMAT = re.compile(r'[A-Za-z0-9_-]{43}')
TEMP_PASSWORD_LENGTH = 10
TEMP_CHARACTER_GROUPS = ('abcdefghjkmnpqrstuvwxyz', 'ABCDEFGHJKMNPQRSTUVWXYZ', '23456789')
TEMP_SPECIALS = '!@#'
ACCOUNT_EMAIL_ACTIONS = {
    'verify': 'Verify email',
    'reset': 'Reset password',
    'admin-email': 'Verify recovery inbox',
    'change-email': 'Confirm sign-in change',
}


def password_value(data, account):
    password = data.get('password') if isinstance(data, dict) else None
    if (not isinstance(password, str) or not 8 <= len(password) <= 128
            or not re.search('[a-z]', password) or not re.search('[A-Z]', password)
            or not re.search('[0-9]', password) or not re.search(r'[^\w\s]|_', password)):
        raise ValidationError({'password': PASSWORD_RULE})
    try:
        validate_password(password, account)
    except PasswordValidationError as error:
        raise ValidationError({'password': error.messages}) from None
    return password


def account_eligible(account):
    return account.is_active and (account.role == 'admin' or (
        account.role in ('student', 'instructor') and account.is_approved and (
            account.role == 'instructor' or BatchEnrollment.objects.filter(student=account).exists()
        )
    ))


def account_can_sign_in(account):
    return account_eligible(account) and (
        account.sign_in_method != 'manual' or account.role == 'admin'
        or (account.email_verified_at is not None and account.temporary_password_until is None)
    )


def _digest(secret):
    return hashlib.sha256(secret.encode('ascii')).hexdigest()


def _cipher():
    configured = settings.ACCOUNT_MAIL_ENCRYPTION_KEY
    if configured:
        return Fernet(configured.encode('ascii'))
    if settings.DEBUG or getattr(settings, 'ACCOUNT_MAIL_TEST_MODE', False):
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(
            ('skillbridge-local-account-mail:' + settings.SECRET_KEY).encode()
        ).digest()))
    raise ValueError('Account mail encryption is unavailable')


def account_mail_available():
    try:
        _cipher()
    except (ValueError, UnicodeError):
        return False
    return True


def clear_challenges(account, purposes=None, *, now=None):
    active = account.account_challenges.filter(consumed_at__isnull=True)
    if purposes is not None:
        active = active.filter(purpose__in=purposes)
    keys = [f'{SECRET_MAIL}{pk}' for pk in active.values_list('pk', flat=True)]
    active.update(consumed_at=now or timezone.now())
    EmailNotice.objects.filter(key__in=keys).update(body='', html_body='')


def issue(account, purpose, lifetime, *, recipient=None, state=None):
    token = secrets.token_urlsafe(32)
    challenge = AccountChallenge.objects.create(
        account=account, purpose=purpose, digest=_digest(token), recipient=recipient or account.email,
        state=state or {}, expires_at=timezone.now() + lifetime,
    )
    return challenge, token


def inspect_challenge(token, purposes):
    if not isinstance(token, str) or not TOKEN_FORMAT.fullmatch(token):
        raise ValidationError({'token': PUBLIC_ERROR})
    challenge = AccountChallenge.objects.filter(
        digest=_digest(token), purpose__in=purposes, consumed_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).first()
    if challenge is None:
        raise ValidationError({'token': PUBLIC_ERROR})
    return challenge


def lock_challenge(token, purposes):
    preliminary = inspect_challenge(token, purposes)
    # All writers lock the account first, then its active challenge.
    account = User.objects.select_for_update().get(pk=preliminary.account_id)
    challenge = AccountChallenge.objects.select_for_update().filter(
        pk=preliminary.pk, consumed_at__isnull=True, expires_at__gt=timezone.now(),
    ).first()
    if challenge is None or not account_eligible(account):
        raise ValidationError({'token': PUBLIC_ERROR})
    return account, challenge


def recovery_recipient(account):
    if account.role != 'admin':
        return account.email if account.email_verified_at and account.sign_in_method == 'manual' else ''
    if account.email.casefold() != settings.ADMIN_RECOVERY_ACCOUNT:
        return ''
    destination = settings.ADMIN_RECOVERY_EMAIL
    return destination if destination and account.verified_recovery_email == destination else ''


def credential_notice(challenge, token, subject, instructions, *, temporary=None, actor=None, enrollment=None):
    frontend = settings.FRONTEND_URL.rstrip('/')
    # Fragments stay out of server requests and are removed from browser history by the page.
    fragment = {'token': token, 'mode': challenge.purpose}
    if challenge.account.role == 'admin':
        fragment['admin'] = '1'
    if challenge.purpose == 'change-email':
        fragment['method'] = challenge.state['method']
    link = f'{frontend}/account-action#{urlencode(fragment)}'
    details = ()
    note = ''
    lines = ['SkillBridge', instructions]
    if temporary:
        details = (('Sign-in email', challenge.account.email), ('Temporary password', temporary))
        note = 'After verifying, sign in with this temporary password. SkillBridge will ask you to choose a new one.'
        lines.extend(f'{label}: {value}' for label, value in details)
        lines.append(note)
    lines.append(f'Open this link to continue: {link}')
    body = '\n\n'.join(lines)
    html = render_skillbridge_email(
        frontend, title=subject, lead=instructions, details=details, note=note,
        action_label=ACCOUNT_EMAIL_ACTIONS[challenge.purpose], action_url=link,
    )
    encrypted = _cipher().encrypt(json.dumps([body, html]).encode()).decode('ascii')
    return EmailNotice.objects.create(
        key=f'{SECRET_MAIL}{challenge.pk}', kind='account', student=challenge.account,
        actor=actor, enrollment=enrollment, batch_id_snapshot=enrollment.batch_id if enrollment else None,
        recipient=challenge.recipient, recipient_name=challenge.account.name, subject=subject, body=encrypted,
    )


def approval_notice(account, subject, body, *, destination=None):
    return EmailNotice.objects.create(
        key=f'account-message:{secrets.token_hex(16)}', kind='account', student=account,
        recipient=destination or account.email, recipient_name=account.name, subject=subject, body=body,
        html_body=render_skillbridge_email(settings.FRONTEND_URL, title=subject, lead=body),
    )


def mail_contents(notice):
    if not notice.key.startswith(SECRET_MAIL):
        return notice.body, notice.html_body
    return json.loads(_cipher().decrypt(notice.body.encode()))


def mail_recipient_is_current(notice):
    account = notice.student
    if account is None or not account_eligible(account):
        return False
    if notice.key.startswith(SECRET_MAIL):
        pk = notice.key.removeprefix(SECRET_MAIL)
        current = AccountChallenge.objects.filter(
            pk=pk, account=account, recipient=notice.recipient, consumed_at__isnull=True,
            expires_at__gt=timezone.now(),
        ).first()
        if current is None or not notice.body:
            return False
        if current.purpose == 'admin-email':
            return account.email == settings.ADMIN_RECOVERY_ACCOUNT and notice.recipient == settings.ADMIN_RECOVERY_EMAIL
        if current.purpose == 'change-email':
            return staff_can_change(current)
        if current.purpose == 'reset':
            return notice.recipient == recovery_recipient(account)
        if current.purpose == 'verify' and notice.enrollment_id and not BatchEnrollment.objects.filter(
            pk=notice.enrollment_id, student=account, batch_id=notice.batch_id_snapshot, batch__status='active',
        ).exists():
            return False
    return notice.recipient.casefold() == account.email.casefold() or (
        account.role == 'admin' and notice.recipient == recovery_recipient(account)
    )


def generate_temporary_password():
    alphabet = ''.join(TEMP_CHARACTER_GROUPS)
    while True:
        characters = [secrets.choice(alphabet) for _ in range(TEMP_PASSWORD_LENGTH - 1)]
        if all(any(character in group for character in characters) for group in TEMP_CHARACTER_GROUPS):
            characters.insert(secrets.randbelow(TEMP_PASSWORD_LENGTH), secrets.choice(TEMP_SPECIALS))
            return ''.join(characters)


def invite_manual(account, *, actor=None, enrollment=None):
    clear_challenges(account, ('verify', 'first-password', 'reset'))
    temporary = generate_temporary_password()
    challenge, token = issue(account, 'verify', VERIFY_LIFETIME)
    account.login_method = 'manual'
    account.email_verified_at = None
    account.temporary_password_until = challenge.expires_at
    account.set_password(temporary)
    account.save(update_fields=['login_method', 'email_verified_at', 'temporary_password_until', 'password'])
    return credential_notice(
        challenge, token, MANUAL_INVITATION_SUBJECT,
        'Verify your email to activate your SkillBridge account. Your verification link and temporary password expire after 24 hours.',
        temporary=temporary, actor=actor, enrollment=enrollment,
    )


def staff_can_change(challenge):
    from .management_access import managed_batches

    state = challenge.state
    staff = User.objects.filter(pk=state.get('staff'), is_active=True,
                                role__in=('instructor', 'admin')).first()
    if staff is None or (staff.role == 'instructor' and not staff.is_approved):
        return False
    return BatchEnrollment.objects.filter(
        student_id=challenge.account_id, batch_id=state.get('batch'),
        batch__status='active', batch__in=managed_batches(staff),
    ).exists()
