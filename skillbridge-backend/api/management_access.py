"""Shared management scopes and deliberately small audit metadata."""
import json

from django.db import connection
from django.db.models import Q, F, Func, IntegerField
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import PermissionDenied, ValidationError
from .models import Assessment, Batch, ManagementAction, User


def require_manager(user):
    if user.role not in ('admin', 'instructor'):
        raise PermissionDenied('Staff only.')


def managed_batches(user):
    require_manager(user)
    rows = Batch.objects.all() if user.role == 'admin' else Batch.objects.filter(instructor=user)
    if user.role != 'admin':
        from .program_scope import assigned_program_ids
        rows = rows.filter(Q(program__isnull=True) | Q(program_id__in=assigned_program_ids(user)))
    length = 'jsonb_array_length' if connection.vendor == 'postgresql' else 'json_array_length'
    return rows.annotate(closeout_version_count=Func(F('closeout_snapshots'), function=length,
                        output_field=IntegerField())).defer('closeout_snapshots')


def instructor_scope_revision(user):
    """Opaque snapshot of access that may change while a live tab is disconnected."""
    from .program_scope import assigned_program_ids

    grants = assigned_program_ids(user).order_by('program_id').values_list(
        'program_id', 'program__is_active', 'program__institute__is_active',
    )
    cohorts = managed_batches(user).order_by('pk', 'enrollments__student_id').values_list(
        'pk', 'program_id', 'institute_id', 'status', 'enrollments__student_id',
        'enrollments__student__is_active', 'enrollments__student__is_approved',
    )
    snapshot = json.dumps([user.pk, list(grants), list(cohorts)])
    return salted_hmac('skillbridge.live-instructor-scope', snapshot, algorithm='sha256').hexdigest()


def managed_assessments(user):
    require_manager(user)
    from .program_scope import assigned_program_ids
    return Assessment.objects.all() if user.role == 'admin' else Assessment.objects.filter(
        Q(batch__in=managed_batches(user)) | (Q(batch__isnull=True, created_by=user) &
        (Q(framework__isnull=True) | Q(framework__program_id__in=assigned_program_ids(user)))))


def selected_instructor(value):
    if type(value) is not int or value <= 0:
        raise ValidationError({'error': 'Choose an active, approved instructor.', 'field': 'instructor_id'})
    owner = User.objects.select_for_update().filter(pk=value, role='instructor', is_active=True, is_approved=True).first()
    if owner is None:
        raise ValidationError({'error': 'Choose an active, approved instructor.', 'field': 'instructor_id'})
    return owner


def batch_payload(batch, student_count=None):
    from .instructor_assignments import program_payload
    return {'id': batch.id, 'name': batch.name, 'status': batch.status,
            'framework_id': batch.framework_id,
            'program_id': batch.program_id, 'institute_id': batch.institute_id,
            'institute_name': batch.institute.name if batch.institute_id else '',
            'program': program_payload(batch.program) if batch.program_id else None,
            'created_at': batch.created_at, 'archived_at': batch.archived_at,
            'instructor_id': batch.instructor_id, 'instructor_name': batch.instructor.name,
            'instructor_photo_url': batch.instructor.photo_url,
            'created_by_id': batch.created_by_id,
            'closeout_versions': batch.closeout_version_count if hasattr(batch, 'closeout_version_count') else len(batch.closeout_snapshots),
            'student_count': student_count if student_count is not None else batch.enrollments.count()}


def record_action(user, action, target_type, target_id, batch_id=None, *,
                  activity_description='', activity_key=None, activity_status='success', **metadata):
    fields = dict(actor=user, actor_name_snapshot=user.name, actor_role=user.role, action=action,
                  target_type=target_type, target_id=target_id, batch_id_snapshot=batch_id,
                  description=activity_description[:400], status=activity_status, metadata=metadata)
    if activity_key:
        return ManagementAction.objects.get_or_create(source_key=activity_key, defaults=fields)[0]
    return ManagementAction.objects.create(**fields)


def assessment_state(assessment):
    return {field: getattr(assessment, field) for field in (
        'batch_id', 'duration_minutes', 'publication_status', 'is_required', 'include_in_competency', 'display_order')}
