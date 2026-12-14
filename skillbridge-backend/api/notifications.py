"""Durable recipient-scoped notices with commit-time live invalidation."""
from django.db import transaction
from django.db.models import Count, Max, Q
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .activity import positive_number
from .change_events import publish_changes
from .management_access import managed_batches
from .models import BatchEnrollment, UserNotification


PAGE_SIZE = 20


def wake_recipients(recipients, topics=('notifications',)):
    changes = {pk: {'topics': list(topics)} for pk in recipients}
    if changes:
        transaction.on_commit(lambda: publish_changes(changes))


def notify_users(recipient_ids, *, source_key, kind, title, message='', destination='',
                 batch_id=None, activity=None, announcement_id=None, live=True):
    recipients = sorted(set(recipient_ids))
    if not recipients:
        return
    UserNotification.objects.bulk_create([
        UserNotification(recipient_id=pk, batch_id=batch_id, source_key=source_key, kind=kind,
                         title=title[:255], message=message[:400], destination=destination, activity=activity,
                         announcement_id=announcement_id)
        for pk in recipients
    ], batch_size=500, ignore_conflicts=True)
    if live:
        wake_recipients(recipients)


def eligible_students(batch_id):
    return BatchEnrollment.objects.filter(
        batch_id=batch_id, batch__status='active', student__role='student',
        student__is_active=True, student__is_approved=True,
    ).values_list('student_id', flat=True)


def visible_notifications(user):
    from .announcements import visible_announcements
    rows = UserNotification.objects.filter(recipient=user).filter(
        Q(announcement__isnull=True) | Q(announcement_id__in=visible_announcements(user).values('pk')),
    )
    if user.role == 'admin':
        return rows
    batches = (BatchEnrollment.objects.filter(student=user, batch__status='active').values('batch_id')
               if user.role == 'student' else managed_batches(user).values('pk'))
    return rows.filter(Q(batch_id__isnull=True) | Q(batch_id__in=batches))


def _serialize(row):
    return {
        'id': row.pk, 'kind': row.kind, 'title': row.announcement.title if row.announcement_id else row.title,
        'message': row.message,
        'destination': row.destination, 'notified_at': row.notified_at,
        'read_at': row.read_at, 'first_opened_at': row.first_opened_at,
    }


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def notification_history(request):
    rows = visible_notifications(request.user)
    unread = rows.filter(read_at__isnull=True)
    mode = request.query_params.get('view', 'all')
    if mode not in ('all', 'unread'):
        raise ValidationError({'view': 'Choose all or unread.'})
    displayed = unread if mode == 'unread' else rows
    page = positive_number(request.query_params.get('page', '1'), 'page')
    limit = min(positive_number(request.query_params.get('limit', str(PAGE_SIZE)), 'limit'), PAGE_SIZE)
    # Keep the bulk-read boundary and both totals in the same DB snapshot.
    totals = rows.aggregate(total=Count('pk'), unread=Count('pk', filter=Q(read_at__isnull=True)),
                            through=Max('id'))
    count = totals['unread'] if mode == 'unread' else totals['total']
    displayed = displayed.filter(pk__lte=totals['through']) if count else displayed.none()
    page = min(page, max(1, (count + limit - 1) // limit))
    offset = (page - 1) * limit
    return Response({
        'count': count, 'page': page, 'page_size': limit, 'unread': totals['unread'],
        'through': totals['through'],
        'results': [_serialize(row) for row in displayed.select_related('announcement')[offset:offset + limit]],
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def update_notification(request, notification_id=None):
    action = request.data.get('action') if isinstance(request.data, dict) else None
    rows = visible_notifications(request.user)
    now = timezone.now()
    if notification_id is None:
        through = request.data.get('through') if isinstance(request.data, dict) else None
        if action != 'read-all' or type(through) is not int or not 1 <= through < 10**18:
            raise ValidationError({'error': 'A valid inbox snapshot is required.'})
        changed = rows.filter(pk__lte=through, read_at__isnull=True).update(read_at=now)
        result = {'updated': changed}
    else:
        if action not in ('open', 'read', 'unread'):
            raise ValidationError({'action': 'Choose open, read or unread.'})
        row = rows.filter(pk=notification_id).first()
        if row is None:
            return Response({'error': 'Notification not found.'}, status=404)
        if action == 'open':
            changed = rows.filter(pk=row.pk).update(
                read_at=Coalesce('read_at', now), first_opened_at=Coalesce('first_opened_at', now),
            )
        elif action == 'read':
            changed = rows.filter(pk=row.pk, read_at__isnull=True).update(read_at=now)
        else:
            changed = rows.filter(pk=row.pk, read_at__isnull=False).update(read_at=None)
        row.refresh_from_db()
        result = _serialize(row)
    if changed:
        wake_recipients([request.user.pk])
    return Response(result)
