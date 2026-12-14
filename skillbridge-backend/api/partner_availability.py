"""Staff-only office details and explicit reviews of the shared position pool."""
import re

from django.core.exceptions import ValidationError as InvalidEmail
from django.core.validators import validate_email
from django.db.models import Count, F, IntegerField, Max, OuterRef, Q, Subquery
from django.db.models.functions import Cast, Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .catalog_validation import invalid, slots_value
from .change_events import notify_changes
from .collection_queries import _integer
from .coordinator_catalog import (CatalogConflict, can_archive_position, can_edit_company,
    can_edit_position, fields, lock_program, partners_for, require_edit, reviewed)
from .cycle_lifecycle import lifecycle_lock, manager, release_suggestions
from .management_access import record_action
from .models import Batch, Company, ManagementAction, Position, User
from .partner_visibility import original_shared_position, position_visibility_q
from .placement_drafts import active_suggestions, digest
from .placement_scope import current_approvals
from .program_scope import active_program


def office_fields(company):
    data = {'office_email': company.office_email, 'office_phone': company.office_phone}
    return {**data, 'revision': digest([company.pk, company.name, company.archived_at, data])}


def office_value(data, field, maximum):
    value = data.get(field)
    if value is None:
        return None
    if not isinstance(value, str) or len(value.strip()) > maximum:
        invalid(field, f'Use at most {maximum} characters.')
    return value.strip() or None


@never_cache
@api_view(['GET', 'PATCH'])
@permission_classes([IsAuthenticated])
@lifecycle_lock
def office(request, company_id, program_id=None):
    manager(request.user, admin=program_id is None)
    writing = request.method == 'PATCH'
    if program_id is not None:
        program = lock_program(request, program_id) if writing else active_program(request.user, program_id)
        rows = Company.objects.filter(pk__in=partners_for(program).values('pk'))
    else:
        if writing:
            require_edit(User.objects.select_for_update().filter(pk=request.user.pk, is_active=True, role='admin').exists())
        rows = Company.objects.all()
    company = get_object_or_404(rows.select_for_update() if writing else rows, pk=company_id)
    if program_id is not None:
        require_edit(can_edit_company(request.user, company, program))
    if writing:
        fields(request.data, {'revision', 'office_email', 'office_phone'})
        reviewed(request.data, office_fields(company)['revision'])
        if company.archived_at:
            raise CatalogConflict({'error': 'Restore the partner before editing office details.'})
        data = {**office_fields(company), **request.data}
        email = office_value(data, 'office_email', 254)
        phone = office_value(data, 'office_phone', 32)
        if email:
            try:
                validate_email(email)
            except InvalidEmail:
                invalid('office_email', 'Enter a valid office email address.')
        if phone and (not re.fullmatch(r'\+?[0-9(][0-9 ().-]*[0-9]', phone)
                      or not 7 <= len(re.sub(r'\D', '', phone)) <= 15
                      or phone.count('(') != phone.count(')')):
            invalid('office_phone', 'Use 7 to 15 digits with an optional + prefix, spaces, periods, parentheses or hyphens.')
        if (email, phone) != (company.office_email, company.office_phone):
            company.office_email, company.office_phone = email, phone
            company.save(update_fields=['office_email', 'office_phone'])
            record_action(request.user, 'partner.office', 'partner', company.pk, program_id=program_id)
    return Response(office_fields(company))


def occupancy(rows):
    totals = rows.filter(position_id=OuterRef('pk')).order_by().values('position_id').annotate(n=Count('pk'))
    return Coalesce(Subquery(totals.values('n'), output_field=IntegerField()), 0)


def openings(program):
    # The reminder is scoped to this program. Every program draws from the same total.
    closed = Batch.objects.filter(program=program, status='archived').aggregate(latest=Max('archived_at'))['latest']
    receipts = ManagementAction.objects.filter(action='position.confirm', target_type='position',
        target_id=OuterRef('pk'), metadata__program_id=program.pk).order_by('-created_at', '-pk')
    visible = Position.objects.filter(position_visibility_q(program)).values('pk')
    rows = Position.objects.filter(pk__in=visible).select_related('company').prefetch_related(
        'eligible_programs__institute').annotate(
        approvals=occupancy(current_approvals()), holds=occupancy(active_suggestions()),
        confirmed=Subquery(receipts.values('created_at')[:1]),
        confirmed_slots=Cast(Subquery(receipts.values('metadata__slots')[:1]), IntegerField()))
    pending = Q(confirmed__isnull=True) | ~Q(confirmed_slots=F('slots_available'))
    if closed:
        pending |= Q(confirmed__lt=closed)
    return rows.annotate(needs_review=pending)


def serialize(row, user, program):
    programs = sorted(f'{p.institute.code} · {p.code}' for p in row.eligible_programs.all())
    if original_shared_position(row, program):
        programs = [f'{program.institute.code} shared catalog']
    remaining = max(0, row.slots_available - row.approvals)
    archived = bool(row.archived_at or row.company.archived_at)
    values = {
        'id': row.pk, 'partner_id': row.company_id, 'partner': row.company.name,
        'title': row.title, 'programs': programs, 'slots': row.slots_available,
        'approved': row.approvals, 'suggested': row.holds, 'remaining': remaining,
        'available': 0 if archived else max(0, remaining - row.holds),
        'archived': bool(row.archived_at), 'partner_archived': bool(row.company.archived_at),
        'can_edit': can_edit_position(user, row, program) and not archived,
        'can_archive': can_archive_position(user, row, program) and not row.company.archived_at,
        'confirmed_at': row.confirmed, 'needs_review': row.needs_review and not archived,
    }
    values['revision'] = digest([program.pk, values, row.archived_at, row.company.archived_at,
                                 row.eligibility_configured_at, sorted(p.pk for p in row.eligible_programs.all())])
    return values


def page(request, program):
    params = request.query_params
    status = params.get('status', 'all')
    active = Q(archived_at__isnull=True, company__archived_at__isnull=True)
    filters = {
        'all': Q(), 'active': active, 'archived': ~active,
        'review': active & Q(needs_review=True),
        'unavailable': active & Q(slots_available__lte=F('approvals') + F('holds')),
    }
    query = params.get('search', '').strip()
    if status not in filters or len(query) > 255:
        raise ValidationError({'error': 'Check the status and search text.'})
    rows = openings(program).filter(filters[status])
    if query:
        rows = rows.filter(Q(title__icontains=query) | Q(company__name__icontains=query))
    size = _integer(params, 'page_size', 8, 50)
    count = rows.count()
    number = min(_integer(params, 'page', 1, 1000000), max(1, (count + size - 1) // size))
    results = rows.order_by('company__name', 'company_id', 'title', 'pk')[(number - 1)*size:number*size]
    return Response({'count': count, 'page': number, 'page_size': size, 'program': program.code,
                     'results': [serialize(row, request.user, program) for row in results]})


def validate_items(data):
    fields(data, {'items'})
    items = data.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        invalid('items', 'Review between 1 and 100 openings at a time.')
    changes = {}
    for item in items:
        if not isinstance(item, dict) or item.get('action') not in ('keep', 'update', 'archive', 'restore'):
            invalid('items', 'Choose a supported availability action.')
        update = item['action'] == 'update'
        fields(item, {'id', 'revision', 'action', 'slots'} if update else {'id', 'revision', 'action'})
        pk = item.get('id')
        if type(pk) is not int or not 0 < pk < 2**63 or pk in changes:
            invalid('items', 'Choose each opening once.')
        changes[pk] = {**item, 'slots': slots_value(item.get('slots')) if update else None}
    return changes


def conflict(change, current):
    if not current:
        return 'This opening is no longer in this program. Remove it from the review.'
    if change.get('revision') != current['revision']:
        return 'The opening or its occupancy changed. Check the latest figures.'
    if current['partner_archived']:
        return 'Restore the partner in the catalog first.'
    action = change['action']
    if action in ('archive', 'restore'):
        if not current['can_archive'] or current['archived'] != (action == 'restore'):
            return 'This archive action is no longer available.'
        if action == 'archive' and current['approved']:
            return 'Resolve current approvals before archiving.'
    elif not current['can_edit']:
        return 'This position cannot be edited in this program.'
    elif action == 'update' and change['slots'] < current['approved']:
        return 'The total cannot be lower than current approvals.'


@never_cache
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@notify_changes('catalog')
@lifecycle_lock
def availability(request, program_id):
    manager(request.user)
    if request.method == 'GET':
        return page(request, active_program(request.user, program_id))
    program = lock_program(request, program_id)
    changes = validate_items(request.data)
    # Acquire the allocation lock before the program and position locks. Validate
    # the whole selection before any archive, suggestion release or audit write.
    rows = openings(program).filter(pk__in=changes).order_by('pk').select_for_update(of=('self',))
    positions = {row.pk: row for row in rows}
    conflicts = []
    for pk, change in changes.items():
        current = serialize(positions[pk], request.user, program) if pk in positions else None
        reason = conflict(change, current)
        if reason:
            conflicts.append({'id': pk, 'error': reason, 'current': current})
    if conflicts:
        return Response({'error': 'Nothing was saved. Review the flagged openings.', 'conflicts': conflicts}, status=409)

    for pk, row in positions.items():
        change = changes[pk]
        action = change['action']
        previous = row.slots_available
        if action in ('archive', 'restore'):
            if action == 'archive':
                release_suggestions(request.user, position_id=pk)
            row.archived_at = timezone.now() if action == 'archive' else None
            row.save(update_fields=['archived_at'])
            record_action(request.user, 'position.' + action, 'position', pk, program_id=program.pk)
        else:
            if action == 'update':
                row.slots_available = change['slots']
                row.save(update_fields=['slots_available'])
            record_action(request.user, 'position.confirm', 'position', pk, program_id=program.pk,
                          previous_slots=previous, slots=row.slots_available)
    return Response({'saved': len(positions)})
