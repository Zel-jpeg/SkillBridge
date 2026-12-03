"""Read-only activity scope for the authenticated user's dashboard and history."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Case, Exists, F, OuterRef, PositiveBigIntegerField, Q, Subquery, Value, When
from django.db.models.functions import Coalesce, NullIf
from django.utils.dateparse import parse_date
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .management_access import managed_batches, record_action
from .models import BatchEnrollment, ManagementAction, User


STUDENT_OJT_ACTIONS = (
    'assessment.submit', 'attempt.retake_requested', 'attempt.retake_request_review',
    'attempt.retake', 'placement.approve', 'placement.reject', 'placement.update',
    'enrollment.activated', 'enrollment.transfer',
)
STATUS_CHOICES = ('success', 'pending', 'denied', 'failed')
MANILA = ZoneInfo('Asia/Manila')
PAGE_SIZE = 20


def positive_number(value, field):
    try:
        if value.isascii() and value.isdecimal() and len(value) <= 18 and int(value) > 0:
            return int(value)
    except AttributeError:
        pass
    raise ValidationError({field: 'Enter a valid positive number.'})


def _scope(user, view):
    rows = ManagementAction.objects.annotate(
        display_name=Coalesce(NullIf('actor_name_snapshot', Value('')), 'actor__name', Value('Former account')),
        display_role=Coalesce(NullIf('actor_role', Value('')), 'actor__role', Value('')),
        student_id=Case(
            When(target_type='student', action__in=STUDENT_OJT_ACTIONS, then=F('target_id')),
            When(actor_role='student', action__in=STUDENT_OJT_ACTIONS, then=F('actor_id')),
            default=Value(None), output_field=PositiveBigIntegerField(),
        ),
    )
    if view == 'mine':
        audience = Q(actor=user)
        if user.role == 'student':
            audience |= Q(student_id=user.pk) & ~Q(action='placement.reject')
        return rows.filter(audience)
    if user.role == 'instructor' and view == 'my-students':
        current = BatchEnrollment.objects.filter(
            batch_id=OuterRef('batch_id_snapshot'), student_id=OuterRef('student_id'),
            batch__in=managed_batches(user).filter(status='active'),
            student__role='student', student__is_active=True, student__is_approved=True,
        )
        return rows.filter(Exists(current), action__in=STUDENT_OJT_ACTIONS)
    if user.role == 'admin' and view in ('instructors', 'students'):
        return rows.filter(display_role={'instructors': 'instructor', 'students': 'student'}[view]).exclude(
            action__startswith='security.',
        )
    raise PermissionDenied('This activity view is outside your scope.')


def _date(value, field):
    try:
        day = parse_date(value) if len(value) == 10 else None
    except (ValueError, OverflowError):
        day = None
    if day is None or not 1900 <= day.year <= 2200:
        raise ValidationError({field: 'Enter a date in YYYY-MM-DD format.'})
    return datetime.combine(day, time.min, tzinfo=MANILA)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def activity_history(request):
    filters = request.query_params
    user = request.user
    scope = filters.get('view', 'mine')
    rows = _scope(user, scope)
    if scope == 'my-students':
        rows = rows.annotate(student_name=Subquery(User.objects.filter(
            pk=OuterRef('student_id'),
        ).values('name')[:1]))
    query = filters.get('q', '').strip()
    if len(query) > 120:
        raise ValidationError({'q': 'Search must contain at most 120 characters.'})
    if query:
        matching = Q(description__icontains=query) | Q(action__icontains=query)
        if user.role != 'student':
            matching |= Q(display_name__icontains=query)
        if scope == 'my-students':
            matching |= Q(student_name__icontains=query)
        rows = rows.filter(matching)
    for parameter, field in (('batch', 'batch_id_snapshot'), ('person', 'actor_id')):
        if filters.get(parameter):
            if parameter == 'person' and scope == 'mine':
                raise ValidationError({'person': 'This view is already scoped to your activity.'})
            pk = positive_number(filters[parameter], parameter)
            if parameter == 'person' and scope == 'my-students':
                field = 'student_id'
            rows = rows.filter(**{field: pk})
    for parameter, maximum in (('action', 60), ('module', 30), ('status', 20)):
        value = filters.get(parameter)
        if value:
            if (len(value) > maximum or not value.isascii() or not value.replace('_', '').replace('.', '').isalnum()
                    or parameter == 'status' and value not in STATUS_CHOICES):
                raise ValidationError({parameter: 'Choose a valid filter.'})
            lookup = 'action__startswith' if parameter == 'module' else parameter
            rows = rows.filter(**{lookup: value + '.' if parameter == 'module' else value})
    start = _date(filters['from'], 'from') if filters.get('from') else None
    end = _date(filters['to'], 'to') if filters.get('to') else None
    if start and end and start > end:
        raise ValidationError({'to': 'End date must be on or after the start date.'})
    if start:
        rows = rows.filter(created_at__gte=start)
    if end:
        rows = rows.filter(created_at__lt=end + timedelta(days=1))
    page = positive_number(filters.get('page', '1'), 'page')
    limit = min(positive_number(filters.get('limit', str(PAGE_SIZE)), 'limit'), PAGE_SIZE)
    count = rows.count()
    page = min(page, max(1, (count + limit - 1) // limit))
    offset = (page - 1) * limit
    return Response({'count': count, 'page': page, 'page_size': limit, 'results': [
        {
            'id': row.pk,
            'actor_id': row.actor_id if user.role != 'student' or row.actor_id == user.pk else None,
            'actor_name': row.display_name if user.role != 'student' or row.actor_id == user.pk else 'SkillBridge',
            'actor_role': row.display_role,
            'student_id': row.student_id,
            'student_name': getattr(row, 'student_name', None),
            'batch_id': row.batch_id_snapshot,
            'action': row.action,
            'module': row.action.split('.', 1)[0],
            'description': row.description or row.action.replace('.', ' ').replace('_', ' ').capitalize(),
            'status': row.status,
            'created_at': row.created_at,
        } for row in rows[offset:offset + limit]
    ]})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def sign_out(request):
    # The JTI is an opaque nonce, never the token or authorization header.
    jti = request.auth.get('jti') if request.auth else None
    record_action(request.user, 'account.sign_out', 'user', request.user.pk,
                  activity_description='Signed out', activity_key=f'sign-out:{jti}' if jti else None)
    return Response(status=204)
