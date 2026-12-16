from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from ...models import Assessment, StudentResponse, UserNotification
from ...notifications import eligible_students, notify_users


SCAN_BATCH_SIZE = 200


def _assessment_ids(assessments):
    # Finish each query before starting the per-assessment transactions.
    # A transaction pool cannot keep a named cursor alive across them.
    ids = assessments.order_by('pk').values_list('pk', flat=True)
    remaining = ids
    while True:
        page = list(remaining[:SCAN_BATCH_SIZE])
        yield from page
        if len(page) < SCAN_BATCH_SIZE:
            return
        remaining = ids.filter(pk__gt=page[-1])


class Command(BaseCommand):
    help = 'Create recipient-scoped 72-, 48-, and 24-hour assessment notices.'

    def handle(self, *args, **options):
        now = timezone.now()
        assessments = Assessment.objects.filter(
            batch__status='active', is_required=True, publication_status='published',
            archived_at__isnull=True, due_at__gt=now, due_at__lte=now + timedelta(hours=72),
        )
        for assessment_id in _assessment_ids(assessments):
            with transaction.atomic():
                assessment = assessments.select_for_update(of=('self',)).filter(pk=assessment_id).first()
                if not assessment:
                    continue
                hours = next(window for window in (24, 48, 72)
                             if assessment.due_at <= now + timedelta(hours=window))
                finalized = StudentResponse.objects.filter(
                    assessment=assessment, student_id=OuterRef('student_id'), retake_allowed=False,
                    status__in=(StudentResponse.STATUS_SUBMITTED, StudentResponse.STATUS_STOPPED),
                )
                key = f'deadline:{assessment.pk}:{assessment.due_at.isoformat()}:{hours}'
                delivered = UserNotification.objects.filter(source_key=key, recipient_id=OuterRef('student_id'))
                students = eligible_students(assessment.batch_id).filter(~Exists(finalized), ~Exists(delivered))
                notify_users(
                    students, source_key=key,
                    kind='deadline', title=f'Required assessment due within {hours} hours',
                    message='Check your assessment list for the exact deadline.',
                    destination='/student/assessments', batch_id=assessment.batch_id,
                )
