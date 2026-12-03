"""Public account continuations and staff-approved student access changes."""

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from .account_credentials import (
    PUBLIC_ERROR, RESET_LIFETIME, SECRET_MAIL, VERIFY_LIFETIME, account_can_sign_in, account_mail_available,
    approval_notice, clear_challenges, credential_notice, inspect_challenge, invite_manual, issue,
    lock_challenge, password_value, recovery_recipient, staff_can_change,
)
from .cycle_lifecycle import lifecycle_lock, lock_state
from .management_access import managed_batches, record_action
from .models import BatchEnrollment, EmailNotice, User
from .notifications import notify_users


class RecoveryThrottle(AnonRateThrottle):
    scope = 'account_recovery'
    rate = '8/minute'


def _data(request):
    if not isinstance(request.data, dict):
        raise ValidationError({'error': 'Provide account details as an object.'})
    return request.data


def _email(value, *, institutional=False):
    address = value.strip().lower() if isinstance(value, str) else ''
    try:
        if len(address) > 254 or (institutional and not address.endswith('@dnsc.edu.ph')):
            raise DjangoValidationError('Invalid address')
        validate_email(address)
    except DjangoValidationError:
        raise ValidationError({'email': 'Enter a valid DNSC email.' if institutional else 'Enter a valid email.'}) from None
    return address


def _consume(challenge):
    challenge.consumed_at = timezone.now()
    challenge.save(update_fields=['consumed_at'])
    EmailNotice.objects.filter(key=f'{SECRET_MAIL}{challenge.pk}').update(body='', html_body='')


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@transaction.atomic
def forgot_password(request):
    if not RecoveryThrottle().allow_request(request, None):
        return Response({'error': 'Please wait a minute before trying again.'}, status=429)
    address = _email(_data(request).get('email'))
    account = User.objects.select_for_update().filter(email__iexact=address).first()
    if account and account_can_sign_in(account) and account_mail_available():
        recipient = recovery_recipient(account)
        if recipient and not account.account_challenges.filter(
            purpose='reset', expires_at__gt=timezone.now(), consumed_at__isnull=True,
        ).exists():
            challenge, token = issue(account, 'reset', RESET_LIFETIME, recipient=recipient)
            credential_notice(
                challenge, token, 'Reset your SkillBridge password',
                'Select Reset password to choose a new password. The link expires in 30 minutes. '
                'If you did not request a reset, you can ignore this email.',
            )
    return Response({'message': 'If this account supports password reset, SkillBridge will send instructions to the verified inbox.'})


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def account_action(request):
    data = _data(request)
    purpose = data.get('mode')
    if purpose not in ('verify', 'first-password', 'reset', 'admin-email', 'change-email'):
        raise ValidationError({'token': PUBLIC_ERROR})
    token = data.get('token')
    google = None
    if purpose == 'change-email':
        preliminary = inspect_challenge(token, (purpose,))
        if preliminary.state.get('method') == 'google':
            from .views import _verified_google_identity
            google, error = _verified_google_identity({'token': data.get('google_token')})
            if error is not None:
                return error
            if not google.get('subject') or google['email'] != preliminary.recipient:
                raise ValidationError({'email': 'Sign in with the DNSC Google account for the replacement address.'})
    return _finish_action(token, purpose, data, google)


@transaction.atomic
def _finish_action(token, purpose, data, google):
    if purpose == 'change-email':
        lock_state()
    account, challenge = lock_challenge(token, (purpose,))
    if purpose == 'verify':
        if account.sign_in_method != 'manual' or account.email != challenge.recipient or (
                not account.temporary_password_until or account.temporary_password_until <= timezone.now()):
            raise ValidationError({'token': PUBLIC_ERROR})
        account.email_verified_at = timezone.now()
        account.save(update_fields=['email_verified_at'])
        activity = record_action(account, 'account.email_verified', 'user', account.pk,
                                 activity_description='Verified SkillBridge email')
        notify_users([account.pk], source_key=f'email-verified:{challenge.pk}', kind='account',
                     title='Your SkillBridge email was verified', activity=activity)
    elif purpose == 'admin-email':
        if (account.role != 'admin' or account.email != settings.ADMIN_RECOVERY_ACCOUNT
                or challenge.recipient != settings.ADMIN_RECOVERY_EMAIL):
            raise ValidationError({'token': PUBLIC_ERROR})
        account.verified_recovery_email = challenge.recipient
        account.save(update_fields=['verified_recovery_email'])
        record_action(account, 'account.recovery_email_verified', 'user', account.pk,
                      activity_description='Verified recovery inbox')
    elif purpose == 'change-email':
        return _apply_student_access(account, challenge, google)
    else:
        if purpose == 'reset':
            valid = account_can_sign_in(account) and challenge.recipient == recovery_recipient(account)
        else:
            valid = (account.sign_in_method == 'manual' and account.email_verified_at is not None
                     and account.temporary_password_until and account.temporary_password_until > timezone.now()
                     and account.email == challenge.recipient)
        if not valid:
            raise ValidationError({'token': PUBLIC_ERROR})
        password = password_value(data, account)
        if account.check_password(password):
            raise ValidationError({'password': 'Choose a password different from the current or temporary password.'})
        account.set_password(password)
        account.temporary_password_until = None
        account.save(update_fields=['password', 'temporary_password_until'])
        clear_challenges(account, ('verify', 'first-password', 'reset'))
        activity = record_action(account, 'account.password_updated', 'user', account.pk,
                                 activity_description='Reset password' if purpose == 'reset' else 'Set a new password')
        notify_users([account.pk], source_key=f'password-update:{challenge.pk}', kind='account',
                     title='Your SkillBridge password changed', activity=activity)
        approval_notice(account, 'Your SkillBridge password changed',
                        'Your SkillBridge password was changed. Contact your coordinator or system administrator if this was unexpected.',
                        destination=challenge.recipient)
        return Response({'message': 'Password updated. Sign in with your new password.'})
    _consume(challenge)
    return Response({'message': 'Email verified. You can now continue to sign in.'})


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def request_admin_recovery_verification(request):
    account = User.objects.select_for_update().get(pk=request.user.pk)
    if request.method == 'GET':
        available = (account.role == 'admin' and account.email == settings.ADMIN_RECOVERY_ACCOUNT
                     and bool(settings.ADMIN_RECOVERY_EMAIL) and account_mail_available())
        return Response({'available': available, 'verified': bool(available and recovery_recipient(account))})
    if account.role != 'admin' or account.email != settings.ADMIN_RECOVERY_ACCOUNT:
        raise PermissionDenied('Only the designated administrator can verify this recovery inbox.')
    address = _email(settings.ADMIN_RECOVERY_EMAIL)
    if not account_mail_available():
        return Response({'error': 'Verification email is currently unavailable.'}, status=503)
    if account.verified_recovery_email == address:
        return Response({'message': 'The configured recovery inbox is already verified.'})
    clear_challenges(account, ('admin-email',))
    challenge, token = issue(account, 'admin-email', VERIFY_LIFETIME, recipient=address)
    credential_notice(challenge, token, 'Verify your SkillBridge recovery inbox',
                      'Confirm this inbox for your administrator account. The verification link expires in 24 hours.')
    return Response({'message': 'Recovery verification queued for the configured inbox. If you don’t see the email, check Spam or Junk. If you deleted it, check Trash.'})


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
@lifecycle_lock
def student_access(request, batch_id, student_id):
    staff = request.user
    if staff.role not in ('admin', 'instructor'):
        raise PermissionDenied()
    rows = BatchEnrollment.objects.filter(
        batch__in=managed_batches(staff).filter(status='active'), student__is_active=True,
        student__is_approved=True, student__role='student',
    )
    if request.method == 'GET':
        enrollment = get_object_or_404(rows.select_related('student'), batch_id=batch_id, student_id=student_id)
        return Response({'email': enrollment.student.email, 'login_method': enrollment.student.sign_in_method,
                         'can_resend': bool(enrollment.student.temporary_password_until)})
    enrollment = get_object_or_404(rows.select_for_update(of=('self',)), batch_id=batch_id, student_id=student_id)
    account = User.objects.select_for_update().get(pk=student_id)
    data = _data(request)
    if not account_mail_available():
        return Response({'error': 'Account email delivery is currently unavailable.'}, status=503)
    if data.get('action') == 'resend':
        if account.sign_in_method != 'manual' or not account.temporary_password_until:
            raise ValidationError({'error': 'Only pending manual invitations can be reissued.'})
        invite_manual(account, actor=staff, enrollment=enrollment)
        record_action(staff, 'account.invitation_reissued', 'student', account.pk, batch_id,
                      activity_description='Reissued student account invitation')
        return Response({'message': 'A new invitation was queued.'})
    if data.get('identity_confirmed') is not True:
        raise ValidationError({'error': 'Confirm the student’s identity using the school process.'})
    method = data.get('login_method')
    if method not in ('manual', 'google'):
        raise ValidationError({'login_method': 'Choose Google or manual sign-in.'})
    email = _email(data.get('email'), institutional=method == 'google')
    if email == account.email and method == account.sign_in_method:
        raise ValidationError({'error': 'Choose a changed email or sign-in method.'})
    if User.objects.filter(email__iexact=email).exclude(pk=account.pk).exists():
        raise ValidationError({'email': 'The replacement address is already in use.'})
    clear_challenges(account, ('change-email',))
    challenge, token = issue(account, 'change-email', VERIFY_LIFETIME, recipient=email, state={
        'staff': staff.pk, 'batch': batch_id, 'method': method,
    })
    credential_notice(challenge, token, 'Confirm your SkillBridge access change',
                      'Your coordinator confirmed your identity. Approve the change within 24 hours to use this address.',
                      actor=staff, enrollment=enrollment)
    record_action(staff, 'account.change_requested', 'student', account.pk, batch_id, activity_status='pending',
                  activity_description='Confirmed student identity and requested an access change')
    return Response({'message': 'Confirmation queued. The existing sign-in stays active until the student confirms.'})


def _apply_student_access(account, challenge, google):
    if not staff_can_change(challenge):
        raise ValidationError({'token': PUBLIC_ERROR})
    method = challenge.state['method']
    if method == 'google' and (not google or google['email'] != challenge.recipient):
        raise ValidationError({'email': 'Verify the replacement DNSC Google account.'})
    account.email = challenge.recipient
    account.google_subject = google['subject'] if method == 'google' else None
    account.login_method = method
    account.email_verified_at = timezone.now()
    account.temporary_password_until = None
    account.set_unusable_password()
    try:
        with transaction.atomic():
            account.save(update_fields=['email', 'google_subject', 'login_method', 'email_verified_at',
                                        'temporary_password_until', 'password'])
    except IntegrityError:
        raise ValidationError({'email': 'This address or Google account is already in use.'}) from None
    clear_challenges(account)
    if method == 'manual':
        invite_manual(account)
    staff = User.objects.get(pk=challenge.state['staff'])
    record_action(staff, 'account.changed', 'student', account.pk, challenge.state['batch'],
                  activity_description='Applied a verified student access change')
    record_action(account, 'account.access_updated', 'user', account.pk,
                  activity_description='Confirmed new SkillBridge sign-in details')
    return Response({'message': 'Access updated. Check your inbox for manual sign-in instructions. If you don’t see the email, check Spam or Junk. If you deleted it, check Trash.' if method == 'manual'
                     else 'Access updated. Sign in with the confirmed Google account.'})
