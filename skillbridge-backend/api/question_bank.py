"""Program-scoped Question Bank. Only deliberate preview returns answer keys."""
import unicodedata
from uuid import UUID

from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .competencies import DefinitionChanged, digest, readable_programs, staff
from .management_access import managed_assessments, record_action
from .models import BankChoice, BankQuestion, ManagementAction, Question, SkillCategory
from .program_scope import active_program
from .request_validation import parse_question_fields


def invalid(message):
    raise ValidationError({'error': message})


def positive(value):
    return type(value) is int and 0 < value < 2**63


def visible(user):
    programs = readable_programs(user).filter(is_active=True, institute__is_active=True)
    rows = BankQuestion.objects.filter(program__in=programs).filter(Q(creator=user) | Q(shared=True))
    if user.role != 'admin':
        rows = rows.filter(Q(creator=user) | Q(archived_at=None))
    return rows


def reference(row):
    return {'id': row.id, 'revision': row.revision}


def summary(row, user):
    framework = row.category.framework
    mine = row.creator_id == user.id
    return {**reference(row), 'question_text': row.question_text, 'question_type': row.question_type,
            'category_id': row.category_id, 'category': row.category_label, 'program_id': row.program_id,
            'program': row.program.code, 'framework_id': framework.id, 'version': framework.version,
            'framework': framework.name, 'creator': row.creator.name, 'mine': mine, 'shared': row.shared,
            'archived': bool(row.archived_at), 'used': getattr(row, 'used', False),
            'can_restore': user.role == 'admin' or row.archived_by_id == user.id,
            'needs_review': not framework.is_active or row.category_label != row.category.name}


def library(request):
    user, params = request.user, request.query_params
    base = visible(user)
    rows = base.filter(archived_at__isnull=params.get('state') != 'archived')
    search = params.get('search') or params.get('q')
    if search:
        rows = rows.filter(question_text__icontains=search.strip()[:250])
    for key, field in [('program', 'program_id'), ('institute', 'program__institute_id'),
                       ('framework', 'category__framework_id'), ('category', 'category_id'), ('creator', 'creator_id')]:
        value = params.get(key)
        if value:
            if len(value) > 19 or not value.isdecimal() or not positive(int(value)):
                invalid('Select a valid filter.')
            rows = rows.filter(**{field: int(value)})
    if params.get('type'):
        rows = rows.filter(question_type=params['type'])
    if params.get('scope') == 'mine':
        rows = rows.filter(creator=user)
    elif params.get('scope') in ('private', 'shared'):
        rows = rows.filter(shared=params['scope'] == 'shared')
    copies = Question.objects.filter(bank_question_id=OuterRef('pk'), assessment__in=managed_assessments(user))
    rows = rows.annotate(used=Exists(copies))
    if params.get('usage'):
        rows = rows.filter(used=params['usage'] == 'used')
    if params.get('count_only') == '1':
        return Response({'pagination': {'count': rows.count()}}, headers={'Cache-Control':'private, no-store'})
    if params.get('program'):
        base = base.filter(program_id=int(params['program']))
    order = 'question_text' if params.get('sort') == 'title' else '-updated_at'
    page = Paginator(rows.select_related('category__framework','program','creator').order_by(order, 'id'), 10
                     ).get_page(params.get('page', '1'))
    # Scope filter choices before calculating counts, including for administrators.
    facets = base.order_by().values_list('program__institute_id','program__institute__name',
        'program_id','program__code','category__framework_id','category__framework__name',
        'category__framework__version','category_id','category_label','creator_id','creator__name').distinct()
    options = {key: {} for key in ('institute','program','framework','category','creator')}
    for iid, inst, pid, code, fid, name, version, cid, label, uid, creator in facets:
        options['institute'][iid] = inst
        options['program'][pid] = code
        options['framework'][fid] = f'{code} · {name} v{version}'
        options['category'][cid] = f'{label} · {code} v{version}'
        options['creator'][uid] = creator or f'Author {uid}'
    return Response({'items': [summary(row, user) for row in page], 'total': page.paginator.count,
                     'page': page.number, 'available': base.count(), 'filters': options, 'admin': user.role == 'admin'},
                    headers={'Cache-Control':'private, no-store'})


def lookup(user, refs, *, program=None, lock=False, archive=False):
    if not isinstance(refs, list) or not refs:
        invalid('Select questions first.')
    for ref in refs:
        if not isinstance(ref, dict) or not positive(ref.get('id')) or not positive(ref.get('revision')):
            invalid('Use valid question references and revisions.')
    rows = visible(user).filter(id__in=[r['id'] for r in refs]).select_related('category__framework', 'program', 'creator')
    if program:
        rows = rows.filter(program_id=program)
    if lock:
        rows = rows.select_for_update(of=('self',)).order_by('id')
    else:
        rows = rows.prefetch_related('choices')
    found = {row.id: row for row in rows}
    stale = []
    for ref in refs:
        row = found.get(ref['id'])
        if not row or row.revision != ref['revision'] or (row.archived_at and not archive):
            stale.append(ref['id'])
    if stale:
        raise DefinitionChanged({'error': 'Some bank questions changed or are unavailable. Review those selections.',
                                 'stale_ids': stale})
    return [found[ref['id']] for ref in refs]


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def preview(request):
    staff(request.user)
    if not isinstance(request.data, dict):
        invalid('Select questions first.')
    refs = request.data.get('items')
    archive = request.data.get('archive') is True
    # Keep revision and choices consistent through concurrent edits.
    rows = lookup(request.user, refs, lock=True, archive=archive)
    from django.db.models import prefetch_related_objects
    prefetch_related_objects(rows, 'choices')
    items = []
    for row in rows:
        choices = [{'text': c.text, 'is_correct': c.is_correct} for c in row.choices.all()]
        items.append({**summary(row, request.user), 'choices': choices,
                      'correct_answer': next(c['text'] for c in choices if c['is_correct'])})
    return Response({'items': items}, headers={'Cache-Control': 'private, no-store'})


def normalized(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def content(program, item):
    try:
        data = parse_question_fields(item)
    except ValueError as exc:
        invalid(str(exc))
    if not positive(data.get('category_id')):
        invalid('Assign a skill category before saving to the bank.')
    category = get_object_or_404(SkillCategory, pk=data['category_id'], framework__program=program,
                                 framework__is_active=True)
    data['category'] = category.name
    from .views import _question_error
    error = _question_error(data)
    if error:
        invalid(error)
    kind = data['question_type']
    if kind == 'identification':
        choices = [(data['correct_answer'], True)]
    else:
        choices = [(c.get('text','').strip(), c['is_correct']) for c in data['choices']]
        if not 2 <= len(choices) <= (2 if kind == 'truefalse' else 4):
            invalid('Use two to four choices for multiple choice or exactly True and False.')
        if any(not text for text, _ in choices) or len({normalized(text) for text, _ in choices}) != len(choices):
            invalid('Use distinct, non-empty choices.')
    if any('\x00' in value for value in [data['question_text'], *(text for text, _ in choices)]):
        invalid('Remove invalid characters from the question.')
    options = sorted(normalized(text) for text, _ in choices) if kind != 'identification' else []
    values = dict(category=category, category_label=category.name, question_type=kind,
                  question_text=data['question_text'], fingerprint=digest([normalized(data['question_text']),kind,options]))
    return values, choices


def replace_choices(row, choices):
    row.choices.all().delete()
    BankChoice.objects.bulk_create([BankChoice(parent=row, ordinal=i, text=text, is_correct=correct)
                                    for i, (text, correct) in enumerate(choices)])


def duplicates(user, program, parsed, exclude=None):
    from collections import defaultdict
    known = defaultdict(set)
    matches = visible(user).filter(program=program, archived_at=None,
                                   fingerprint__in=[v['fingerprint'] for v, _ in parsed]).exclude(pk=exclude)
    for fp, key in matches.filter(choices__is_correct=True).values_list('fingerprint','choices__text'):
        known[fp].add(key)
    different = False
    positions = []
    for i, (values, choices) in enumerate(parsed, 1):
        keys = known[values['fingerprint']]
        key = next(text for text, correct in choices if correct)
        if keys:
            positions.append(str(i))
            different |= bool(keys - {key})
        keys.add(key)
    if positions:
        message = 'Possible duplicate at selection ' + ', '.join(positions[:10]) + '.'
        if different:
            message += ' Answer keys differ.'
        raise DefinitionChanged({'error': message, 'duplicate': True})


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def bank(request):
    user, data = request.user, request.data
    staff(user)
    if request.method == 'GET':
        return library(request)
    if not isinstance(data, dict) or not isinstance(data.get('items'), list) or not data['items']:
        invalid('Choose at least one question.')
    program = active_program(user, data.get('program_id'), lock=True)
    try:
        nonce = str(UUID(str(data.get('request_id'))))
    except ValueError:
        invalid('Provide a valid request ID.')
    if 'assessment_id' in data:
        if not positive(data['assessment_id']):
            invalid('Choose an accessible assessment.')
        get_object_or_404(managed_assessments(user), pk=data['assessment_id'], framework__program=program)
    key = f'bank:{user.pk}:{program.pk}:{nonce}'
    prior = ManagementAction.objects.filter(source_key=key).first()
    if prior:
        return Response({'items': prior.metadata['items']})
    parsed = [content(program, item) for item in data['items']]
    if data.get('allow_duplicates') is not True:
        duplicates(user, program, parsed)
    results = []
    for values, choices in parsed:
        row = BankQuestion.objects.create(creator=user, program=program, **values)
        replace_choices(row, choices)
        results.append(reference(row))
    record_action(user, 'bank.save', 'bank_question', results[0]['id'], program_id=program.id, items=results,
                  activity_key=key)
    return Response({'items': results}, status=201)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def change(request, pk):
    user, data = request.user, request.data
    staff(user)
    if not isinstance(data, dict) or not positive(pk):
        invalid('Select a question and an action.')
    source = get_object_or_404(visible(user).only('program_id'), pk=pk)
    program = active_program(user, source.program_id, lock=True)
    row = get_object_or_404(visible(user).select_for_update(), pk=pk)
    action = data.get('action')
    if row.creator_id != user.id and not (user.role == 'admin' and row.shared and action in ('archive','restore')):
        raise PermissionDenied('Only the creator can change this question.')
    if not positive(data.get('revision')) or data['revision'] != row.revision:
        raise DefinitionChanged({'error':'The question changed. Refresh and review it again.'})
    if bool(row.archived_at) != (action == 'restore'):
        raise DefinitionChanged({'error':'Refresh to review the current archive status.'})
    if action == 'restore':
        if row.archived_by_id != user.id and user.role != 'admin':
            raise PermissionDenied('Only an administrator can restore a moderated question.')
        if row.category.framework.program_id != program.id or not row.category.framework.is_active:
            invalid('This question needs an active skill set. Save a new copy under a current category.')
        row.archived_at = row.archived_by = None
    elif action == 'archive':
        row.archived_at, row.archived_by = timezone.now(), user
    elif action in ('share', 'private'):
        row.shared = action == 'share'
    elif action == 'edit':
        values, choices = content(program, data.get('item'))
        if data.get('allow_duplicates') is not True:
            duplicates(user, program, [(values, choices)], exclude=pk)
        for field, value in values.items():
            setattr(row, field, value)
        replace_choices(row, choices)
    else:
        invalid('Choose a supported action.')
    row.revision += 1
    row.save()
    record_action(user, f'bank.{action}', 'bank_question', pk, revision=row.revision, program_id=program.id)
    return Response(reference(row))


def check_copies(user, framework, fields):
    """Called inside assessment writes, after target scope and category validation."""
    additions = [field for field in fields if 'bank' in field]
    if not additions:
        return
    if not framework:
        invalid('Choose a program skill set before copying from the bank.')
    active_program(user, framework.program_id, lock=True)
    rows = lookup(user, [field['bank'] for field in additions], program=framework.program_id, lock=True)
    for field, row in zip(additions, rows):
        if not field.get('question_text'):
            invalid('A copied question needs text.')
        if (row.category.framework_id != framework.id or row.category_label != row.category.name or
                not row.category.framework.is_active) and not field.get('_category'):
            invalid('Review the category in the destination skill set before copying.')
        field['bank'] = reference(row)


def lineage(fields):
    ref = fields.get('bank')
    return {'bank_question_id': ref['id'], 'bank_revision': ref['revision']} if ref else {}


def audit_copies(user, assessment, fields):
    items = [field['bank'] for field in fields if field.get('bank')]
    if items:
        record_action(user, 'bank.copy', 'assessment', assessment.id, assessment.batch_id, items=items)
