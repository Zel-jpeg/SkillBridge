"""Publish timed announcements to audiences resolved by Django access rules."""
from django.db import transaction
from django.db.models import Exists, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .activity import positive_number
from .assessment_progress import current_enrollment
from .cycle_lifecycle import lifecycle_lock
from .management_access import managed_batches, record_action, require_manager
from .models import Announcement, Batch, BatchEnrollment, InstructorAssignment, Program, User, UserNotification
from .notifications import notify_users, wake_recipients
from .program_scope import assigned_program_ids


ROLES = ('student', 'instructor', 'admin')
AUDIENCES = ('everyone', 'role', 'program', 'batch')
PAGE_SIZE = 12


def visible_announcements(user, now=None):
    now = now or timezone.now()
    allowed = Q(audience='everyone') | Q(audience='role', audience_role=user.role)
    if user.role == 'instructor':
        allowed |= Q(audience='program', program_id__in=assigned_program_ids(user).values('program_id'))
        allowed |= Q(audience='batch', batches__in=managed_batches(user).filter(status='active').values('pk'))
    if user.role == 'student':
        enrollment = current_enrollment(user)
        if user.program_id:
            allowed |= Q(audience='program', program_id=user.program_id)
        if enrollment and enrollment.batch.status == 'active':
            allowed |= Q(audience='batch', batches__pk=enrollment.batch_id)
    return Announcement.objects.filter(allowed, withdrawn_at__isnull=True).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now),
    ).distinct()


def _recipients(audience, role='', program_id=None, batch_ids=()):
    enrollments = BatchEnrollment.objects.filter(student_id=OuterRef('pk'))
    accounts = User.objects.filter(is_active=True).filter(
        Q(role='admin') | Q(role='instructor', is_approved=True) |
        (Q(role='student', is_approved=True) & Q(Exists(enrollments))),
    )
    if audience == 'role':
        accounts = accounts.filter(role=role)
    elif audience == 'program':
        grants = InstructorAssignment.objects.filter(
            instructor_id=OuterRef('pk'), program_id=program_id, is_active=True,
            program__is_active=True, program__institute__is_active=True,
        )
        accounts = accounts.filter(Q(role='student', program_id=program_id) |
                                   (Q(role='instructor') & Q(Exists(grants))))
    elif audience == 'batch':
        # current_enrollment selects the newest active batch for a student.
        current = enrollments.filter(batch__status='active').order_by('-enrolled_at', '-id').values('batch_id')[:1]
        grants = InstructorAssignment.objects.filter(
            instructor_id=OuterRef('instructor_id'), program_id=OuterRef('program_id'),
            is_active=True, program__is_active=True, program__institute__is_active=True,
        )
        managed = Batch.objects.filter(
            pk__in=batch_ids, instructor_id=OuterRef('pk'), status='active',
        ).filter(Q(program__isnull=True) | Q(Exists(grants)))
        accounts = accounts.annotate(current_batch=Subquery(current)).filter(
            Q(role='student', current_batch__in=batch_ids) |
            (Q(role='instructor') & Q(Exists(managed))),
        )
    return accounts


def _content(data):
    if not isinstance(data, dict):
        raise ValidationError({'error': 'Announcement details must be an object.'})
    result = {}
    for field, maximum in (('title', 120), ('message', 4000)):
        value = data.get(field)
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= maximum:
            raise ValidationError({field: f'Enter between 1 and {maximum} characters.'})
        result[field] = value.strip()
    result['important'] = data.get('important', False)
    if type(result['important']) is not bool:
        raise ValidationError({'important': 'Choose whether the announcement is important.'})
    expiry = data.get('expires_at')
    if expiry:
        try:
            stamp = parse_datetime(expiry) if isinstance(expiry, str) and len(expiry) <= 40 else None
        except (ValueError, OverflowError):
            stamp = None
        if stamp is None or not timezone.is_aware(stamp) or stamp <= timezone.now():
            raise ValidationError({'expires_at': 'Choose a future expiry date and time.'})
        result['expires_at'] = stamp
    else:
        result['expires_at'] = None
    return result


def _audience(user, data):
    value = data.get('audience')
    if value not in AUDIENCES:
        raise ValidationError({'audience': 'Choose an audience.'})
    if user.role == 'instructor' and value != 'batch':
        raise PermissionDenied('Instructors can publish only to their active batches.')
    role, program, batches = '', None, []
    label = 'Everyone'
    if value == 'role':
        role = data.get('audience_role')
        if role not in ROLES:
            raise ValidationError({'audience_role': 'Choose a recipient role.'})
        label = {'student': 'Students', 'instructor': 'Instructors', 'admin': 'Administrators'}[role]
    elif value == 'program':
        program_id = data.get('program_id')
        if type(program_id) is not int or not 1 <= program_id < 10**18:
            raise ValidationError({'program_id': 'Choose a valid program.'})
        program = get_object_or_404(Program.objects.filter(is_active=True, institute__is_active=True), pk=program_id)
        label = f'{program.code} · {program.name}'
    elif value == 'batch':
        ids = data.get('batch_ids')
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 100
                or any(type(pk) is not int or not 1 <= pk < 10**18 for pk in ids)):
            raise ValidationError({'batch_ids': 'Choose between 1 and 100 active batches.'})
        batches = list(managed_batches(user).filter(pk__in=ids, status='active').order_by('name', 'pk'))
        if len(batches) != len(set(ids)):
            raise PermissionDenied('One or more batches are outside your active scope.')
        label = ', '.join(batch.name for batch in batches)
    return value, role, program, batches, label


def _published_scope(user):
    require_manager(user)
    if user.role == 'admin':
        return Announcement.objects.all()
    managed = managed_batches(user).filter(status='active').values('pk')
    outside_scope = Announcement.batches.through.objects.filter(announcement_id=OuterRef('pk')).exclude(batch_id__in=managed)
    return Announcement.objects.filter(publisher=user, audience='batch', batches__in=managed).filter(
        ~Exists(outside_scope),
    ).distinct()


def _with_delivery(rows, user):
    # Active posts can be visible without a publication-time delivery.
    delivery = UserNotification.objects.filter(announcement_id=OuterRef('pk'), recipient=user)
    return rows.annotate(notification_id=Subquery(delivery.order_by().values('pk')[:1]))


def _serialize(item, manage=False):
    result = {
        'id': item.pk, 'title': item.title, 'message': item.message, 'publisher': item.publisher_name,
        'published_at': item.published_at, 'expires_at': item.expires_at,
        'important': item.important, 'withdrawn_at': item.withdrawn_at,
    }
    if manage:
        result['audience'] = item.audience
    else:
        result['notification_id'] = item.notification_id
    return result


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
@lifecycle_lock
def announcements(request):
    user = request.user
    if request.method == 'GET':
        view = request.query_params.get('view', 'all')
        if view == 'options':
            require_manager(user)
            return Response({
                'batches': list(managed_batches(user).filter(status='active').values('id', 'name')),
                'programs': list(Program.objects.filter(is_active=True, institute__is_active=True).values('id', 'code', 'name'))
                    if user.role == 'admin' else [],
            })
        if view not in ('all', 'important', 'manage'):
            raise ValidationError({'view': 'Choose a valid announcement view.'})
        rows = _published_scope(user) if view == 'manage' else visible_announcements(user)
        if view != 'manage':
            rows = _with_delivery(rows, user)
        if view == 'important':
            rows = rows.filter(important=True)
        count = rows.count()
        page = min(positive_number(request.query_params.get('page', '1'), 'page'), max(1, (count + PAGE_SIZE - 1) // PAGE_SIZE))
        offset = (page - 1) * PAGE_SIZE
        return Response({'count': count, 'page': page, 'page_size': PAGE_SIZE,
                         'results': [_serialize(item, manage=view == 'manage') for item in rows[offset:offset + PAGE_SIZE]]})
    require_manager(user)
    values = _content(request.data)
    audience, role, program, batches, label = _audience(user, request.data)
    batch_ids = [batch.pk for batch in batches]
    targets = _recipients(audience, role, program.pk if program else None, batch_ids)
    if request.data.get('preview') is True:
        return Response({'audience': label, 'recipient_count': targets.count()})
    if request.data.get('confirm') is not True:
        raise ValidationError({'confirm': 'Preview and confirm the audience before publishing.'})
    item = Announcement.objects.create(publisher=user, publisher_name=user.name, audience=audience,
                                       audience_role=role, program=program, **values)
    if batches:
        item.batches.set(batches)
    activity = record_action(user, 'announcement.publish', 'announcement', item.pk,
                             activity_description=f'Published {item.title}')
    recipients = {role: [] for role in ROLES}
    for pk, recipient_role in targets.values_list('pk', 'role'):
        recipients[recipient_role].append(pk)
    for recipient_role, ids in recipients.items():
        notify_users(ids, source_key=f'announcement:{item.pk}', kind='announcement', title=item.title,
                     destination=f'/{recipient_role}/announcements?notice={item.pk}', activity=activity,
                     announcement_id=item.pk)
        wake_recipients(ids, ('announcements',))
    wake_recipients([user.pk], ('activity', 'announcements'))
    return Response(_serialize(item, manage=True), status=201)


@api_view(['GET', 'PATCH'])
@permission_classes([IsAuthenticated])
@transaction.atomic
@lifecycle_lock
def announcement_detail(request, announcement_id):
    user = request.user
    if request.method == 'GET':
        rows = _with_delivery(visible_announcements(user), user)
        return Response(_serialize(get_object_or_404(rows, pk=announcement_id)))
    item = get_object_or_404(Announcement.objects.select_for_update(), pk__in=_published_scope(user).values('pk'),
                            pk=announcement_id)
    if item.withdrawn_at:
        return Response({'error': 'This announcement has already been withdrawn.'}, status=409)
    if isinstance(request.data, dict) and request.data.get('withdraw') is True:
        item.withdrawn_at = timezone.now()
        item.save(update_fields=['withdrawn_at'])
        action, description = 'announcement.withdraw', f'Withdrew {item.title}'
    else:
        values = _content(request.data)
        for field, value in values.items():
            setattr(item, field, value)
        item.save(update_fields=list(values))
        action, description = 'announcement.edit', f'Edited {item.title}'
    record_action(user, action, 'announcement', item.pk, activity_description=description)
    recipients = set(item.usernotification_set.values_list('recipient_id', flat=True))
    recipients.update(_recipients(item.audience, item.audience_role, item.program_id,
                                  item.batches.values_list('pk', flat=True)).values_list('pk', flat=True))
    wake_recipients(recipients | {user.pk}, ('announcements', 'notifications'))
    wake_recipients([user.pk], ('activity',))
    return Response(_serialize(item, manage=True))
