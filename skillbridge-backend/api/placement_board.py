"""Reviewed decisions on the assignment board. Share the allocator's lock and history."""
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .change_events import notify_changes
from .management_access import managed_batches
from .models import BatchEnrollment, InstructorAssignment, Position, User
from .opportunity_scope import accepts_batch
from .placement_drafts import active_suggestions, context, digest, lock_state, save_revision
from .placement_scope import current_approvals


class Decision(serializers.Serializer):
    action = serializers.ChoiceField(choices=['assign', 'transfer', 'edit', 'remove'])
    student_id = serializers.IntegerField(min_value=1, max_value=2**63-1)
    batch_id = serializers.IntegerField(min_value=1, max_value=2**63-1)
    position_id = serializers.IntegerField(min_value=1, max_value=2**63-1, required=False)
    placement_id = serializers.IntegerField(min_value=1, max_value=2**63-1, required=False)
    updated_at = serializers.DateTimeField(required=False)
    sync_key = serializers.CharField(max_length=64, required=False)
    remarks = serializers.CharField(allow_blank=True, default='')

    def validate(self, data):
        if data['action'] in ('assign', 'transfer') and not (data.get('position_id') and data.get('sync_key')):
            raise serializers.ValidationError({'error': 'Review the destination and current suggestions first.'})
        if data['action'] != 'assign' and not (data.get('placement_id') and data.get('updated_at')):
            raise serializers.ValidationError({'error': 'Review the current approval first.'})
        if data['action'] == 'remove' and not data['remarks']:
            raise serializers.ValidationError({'error': 'Enter a reason for removal.'})
        return data


def conflict(message):
    return Response({'error': message}, status=409)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('placement')
def board_decision(request):
    user = request.user
    if user.role not in ('admin', 'instructor') or not user.is_active or (
            user.role == 'instructor' and not user.is_approved):
        return Response({'error': 'Staff access required.'}, status=403)
    form = Decision(data=request.data)
    form.is_valid(raise_exception=True)
    try:
        with transaction.atomic():
            return _decide(request, form.validated_data)
    except IntegrityError:
        # Never commit a release if the replacement could not be saved.
        return conflict('Placement changed. Refresh the board and review the current assignment.')


def _decide(request, data):
    from .views import _manual_approval, _record_placement_decision, _serialize_placement

    state = lock_state()
    user, action = request.user, data['action']
    sid, bid = data['student_id'], data['batch_id']
    denied = Response({'error': 'This student or batch is outside your current scope.'}, status=403)
    batch = managed_batches(user).select_for_update(of=('self',)).filter(pk=bid, status='active').first()
    if not batch:
        return denied
    if user.role == 'instructor' and batch.program_id and not InstructorAssignment.objects.select_for_update().filter(
            program_id=batch.program_id, instructor=user, is_active=True,
            program__is_active=True, program__institute__is_active=True).exists():
        return denied
    enrollment = BatchEnrollment.objects.select_for_update().filter(batch=batch, student_id=sid).first()
    if not enrollment:
        return denied
    student = User.objects.select_for_update().filter(pk=sid, role='student').first()
    if not student:
        return denied
    current = current_approvals(student=student).select_for_update(of=('self',))
    previous = None
    if action == 'assign':
        if current.exists():
            return conflict('This student already has an approval. Refresh the board.')
    else:
        previous = current.filter(pk=data['placement_id'], batch=batch).first()
        if not previous or previous.updated_at != data['updated_at']:
            return conflict('This approval changed. Refresh and review it again.')
    if action == 'edit':
        previous.remarks = data['remarks']
        previous.save(update_fields=['remarks', 'updated_at'])
        _record_placement_decision(user, previous, 'placement.update', 'Placement remarks edited', notify=False)
        return Response({'placement': _serialize_placement(previous)})

    if action in ('assign', 'transfer'):
        if not student.is_active or not student.is_approved or enrollment.profile_review_required:
            return conflict('Confirm the student account and batch profile before assignment.')
        target = Position.objects.select_for_update().select_related('company').filter(pk=data['position_id']).first()
        if not target or not accepts_batch(target, batch):
            return conflict('This opening is unavailable for the selected batch.')
        if previous and previous.position_id == target.pk:
            return conflict('Select a different position to transfer.')
        held = active_suggestions().filter(position=target).exclude(student=student).count()
        if current_approvals(position=target).count() + held >= target.slots_available:
            return conflict('No slots remain after approvals and other students’ suggestions.')
        ctx = context()
        if (data['sync_key'] != digest([ctx['signature'], state.revision])
                or (state.revision and state.input_signature != ctx['signature'])):
            return conflict('Suggestions changed. Refresh and review the destination again.')
        if action == 'assign' and ctx['enrollments'].get(sid) != enrollment:
            return conflict('This student’s current enrollment changed. Refresh the board.')

    if previous:
        previous.status = 'removed'
        previous.removed_by = user
        previous.removed_at = timezone.now()
        reason = ('Transferred to ' + target.company.name + ' · ' + target.title
                  if action == 'transfer' else 'Removal reason · ' + data['remarks'])
        previous.remarks = (previous.remarks + '\n' + reason).strip()
        previous.save(update_fields=['status', 'removed_by', 'removed_at', 'remarks', 'updated_at'])
        _record_placement_decision(user, previous, 'placement.update',
                                   'Placement released for transfer' if action == 'transfer' else 'OJT placement removed',
                                   notify=action == 'remove')

    result = previous
    if action != 'remove':
        result = _manual_approval(request, student, batch, target)
        _record_placement_decision(user, result, 'placement.approve',
                                   'OJT placement transferred' if previous else 'OJT placement approved', notify=True)
    active_suggestions().filter(student=student).delete()
    if state.revision:
        state.manual_choices.pop(str(sid), None)
        # The changed signature prompts normal reconciliation of released slots.
        save_revision(state, user, 'board_' + action, state.input_signature)
    return Response({'placement': _serialize_placement(result)}, status=201 if action == 'assign' else 200)
