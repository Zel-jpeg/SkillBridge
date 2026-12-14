"""Immutable bank versions. Assessments and grading keep their own questions."""
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, F, OuterRef, Prefetch, Q, Subquery, When
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .authoring_scope import category_fields
from .competencies import DefinitionChanged, current_framework, digest, expect_digest, framework_payload, readable_programs, staff
from .management_access import record_action
from .models import Assessment, AssessmentTemplate, AssessmentTemplateVersion as Version, AnswerChoice, SkillCategory
from .program_scope import active_program
from .question_bank import check_copies, invalid, positive
from .request_validation import parse_question_fields


def visible(user):
    programs = readable_programs(user).filter(is_active=True, institute__is_active=True)
    return AssessmentTemplate.objects.filter(
        Q(creator=user, program=None) |
        (Q(program__in=programs) & (Q(creator=user) | Q(shared_revision__gt=0)))
    )


def selected(user, pk, revision, *, owner=False, archived=False):
    if not positive(pk) or not positive(revision):
        invalid('Select a saved assessment version.')
    rows = visible(user)
    if not archived:
        rows = rows.filter(archived_by=None)
    template = get_object_or_404(rows.select_for_update(), pk=pk)
    if user.id != template.creator_id:
        if owner:
            raise PermissionDenied('Only the creator can edit this template.')
        if revision != template.shared_revision or (template.archived_by_id and user.role != 'admin'):
            raise DefinitionChanged({'error': 'This version is no longer available. Refresh the bank.'})
    return get_object_or_404(Version, template=template, revision=revision)


def source_version(user, data, framework):
    if 'template' not in data:
        return None
    ref = data['template']
    if not isinstance(ref, dict):
        invalid('Choose a saved assessment.')
    version = selected(user, ref.get('id'), ref.get('revision'))
    if version.template.program_id != (framework.program_id if framework else None):
        invalid('Choose a batch in the same program as the assessment template.')
    return version


def snapshot(assessment):
    questions = assessment.questions.select_related('skill_category').prefetch_related(
        Prefetch('choices', queryset=AnswerChoice.objects.order_by('id'))).order_by('question_order', 'id')
    return [{'question_text': q.question_text, 'question_type': q.question_type,
             'category_id': q.skill_category_id, 'category': q.skill_category.name if q.skill_category_id else '',
             'choices': [{'text': c.choice_text, 'is_correct': c.is_correct} for c in q.choices.all()]}
            for q in questions]


def save_version(user, previous, title, duration, framework, questions, *, editing=False):
    """Serialize writes on the template. Identity never depends on a title match."""
    program_id = framework.program_id if framework else None
    fingerprint = digest([title, duration, framework.id if framework else None, questions])
    template = None
    if previous:
        original = AssessmentTemplate.objects.select_for_update().get(pk=previous.template_id)
        same_program = original.program_id == program_id
        if previous.fingerprint == fingerprint and same_program:
            return previous
        if original.creator_id == user.id and same_program and not original.archived_by_id:
            template = original
    if not template:
        template = AssessmentTemplate.objects.create(creator=user, program_id=program_id)
    latest = template.versions.order_by('-revision').first()
    if latest and latest.fingerprint == fingerprint:
        return latest
    if editing and latest and previous.pk != latest.pk:
        raise DefinitionChanged({'error':'A newer version was saved. Reopen the latest version before editing.'})
    version = Version.objects.create(template=template, revision=latest.revision + 1 if latest else 1,
        title=title, duration_minutes=duration, framework=framework, questions=questions,
        question_count=len(questions), fingerprint=fingerprint)
    template.save(update_fields=['updated_at'])
    record_action(user, 'template.save', 'assessment_template', template.pk, revision=version.revision,
                  question_count=len(questions))
    return version


def capture(user, assessment):
    if assessment.publication_status != Assessment.PUBLICATION_PUBLISHED:
        return
    questions = snapshot(assessment)
    if not questions:
        return
    version = save_version(user, assessment.bank_version, assessment.title, assessment.duration_minutes,
                           assessment.framework, questions)
    if assessment.bank_version_id != version.id:
        Assessment.objects.filter(pk=assessment.id).update(bank_version=version)
        assessment.bank_version = version


def summary(version, user):
    t = version.template
    mine = t.creator_id == user.id
    return {'id': t.pk, 'revision': version.revision, 'title': version.title,
            'duration_minutes': version.duration_minutes, 'question_count': version.question_count,
            'creator': t.creator.name, 'mine': mine, 'program_id': t.program_id,
            'program': t.program.code if t.program_id else 'Shared IC skills',
            'framework_id': version.framework_id, 'framework': version.framework.name if version.framework_id else '',
            'framework_version': version.framework.version if version.framework_id else None,
            'shared_revision': t.shared_revision, 'archived': bool(t.archived_by_id),
            'can_restore': user.role == 'admin' or t.archived_by_id == user.id}


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def templates(request):
    user, params = request.user, request.query_params
    base = visible(user)
    if user.role != 'admin':
        base = base.filter(Q(creator=user) | Q(archived_by=None))
    most_recent = Version.objects.filter(template_id=OuterRef('template_id')).order_by('-revision')
    versions = Version.objects.filter(template__in=base, revision=Case(
        When(template__creator=user, then=Subquery(most_recent.values('revision')[:1])),
        default=F('template__shared_revision')))
    rows = versions.filter(template__archived_by__isnull=params.get('state') != 'archived')
    if params.get('search'):
        rows = rows.filter(title__icontains=params['search'].strip()[:250])
    if params.get('program'):
        value = params['program']
        if not value.isdecimal() or len(value)>19 or not positive(int(value)):
            invalid('Choose a program.')
        rows = rows.filter(template__program_id=int(value))
    if params.get('scope') == 'mine':
        rows = rows.filter(template__creator=user)
    elif params.get('scope') == 'shared':
        rows = rows.filter(template__shared_revision__gt=0)
    elif params.get('scope') == 'private':
        rows = rows.filter(template__shared_revision=0)
    if params.get('count_only') == '1':
        return Response({'pagination': {'count': rows.count()}}, headers={'Cache-Control':'private, no-store'})
    programs = dict(base.filter(program__isnull=False).values_list('program_id','program__code').distinct())
    sort = 'title' if params.get('sort') == 'title' else '-created_at'
    page = Paginator(rows.defer('questions').select_related('template__creator','template__program','framework')
                     .order_by(sort,'id'), 10).get_page(params.get('page','1'))
    return Response({'items':[summary(v,user) for v in page], 'page':page.number, 'total':page.paginator.count,
                     'available':base.count(), 'filters':{'program':programs}}, headers={'Cache-Control':'private, no-store'})


def edited_questions(user, data, template):
    program = template.program
    framework = None
    if program:
        framework_id = data.get('framework_id')
        if not positive(framework_id):
            invalid('Choose a saved skill set.')
        framework = current_framework(user, program, framework_id, lock=True)
        if not framework.is_active:
            invalid('Choose an active skill set.')
        expect_digest(data.get('framework_digest'), framework_payload(framework, user)['digest'])
    elif data.get('framework_id') is not None:
        invalid('This template uses shared categories.')
    raw = data.get('questions')
    if not isinstance(raw, list) or not raw:
        invalid('Add at least one question.')
    from .views import _question_error, _question_category_name
    catalog = list(framework.categories.all() if framework else SkillCategory.objects.filter(framework=None))
    by_id = {c.pk:c for c in catalog}
    by_name = {c.name.casefold():c for c in catalog}
    parsed, questions = [], []
    for item in raw:
        try:
            fields = parse_question_fields(item)
            category_fields(fields, framework, _question_category_name, category_cache=by_id)
        except ValueError as exc:
            invalid(str(exc))
        error = _question_error(fields)
        if error:
            invalid(error)
        category = fields.get('_category') if framework else by_name.get(fields['category'].casefold())
        if not category:
            invalid('Select a saved skill category.')
        choices = [{'text':c['text'].strip(), 'is_correct':c['is_correct']} for c in fields['choices']
                   if c.get('text','').strip()]
        if fields['question_type'] == 'identification':
            choices = [{'text':fields['correct_answer'], 'is_correct':True}]
        elif len(choices) > (2 if fields['question_type']=='truefalse' else 4):
            invalid('Review the number of answer choices.')
        parsed.append(fields)
        questions.append({'question_text':fields['question_text'], 'question_type':fields['question_type'],
                          'category_id':category.pk, 'category':category.name, 'choices':choices})
    check_copies(user, framework, parsed)
    return framework, questions


@api_view(['POST','PATCH'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def template_detail(request, pk):
    user, data = request.user, request.data
    staff(user)
    if not isinstance(data, dict) or not positive(pk):
        invalid('Select a saved assessment.')
    action = 'preview' if request.method == 'POST' else data.get('action')
    initial = get_object_or_404(visible(user), pk=pk)
    if initial.program_id and action != 'preview':
        active_program(user, initial.program_id, lock=True)
    moderator = user.role == 'admin' and action in ('archive','restore')
    version = selected(user, pk, data.get('revision'), owner=action!='preview' and not moderator,
                       archived=action in ('preview','restore'))
    t = version.template
    if action == 'preview':
        history = t.versions.order_by('-revision').values('revision','title','question_count','created_at')
        return Response({**summary(version,user), 'questions': version.questions,
                         'history': list(history) if t.creator_id == user.id else []},
                        headers={'Cache-Control':'private, no-store'})
    if action == 'edit':
        title, duration = data.get('title'), data.get('duration_minutes')
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 255 or not positive(duration) or duration > 2147483647:
            invalid('Enter a valid title and duration.')
        framework, questions = edited_questions(user, data, t)
        saved = save_version(user, version, title.strip(), duration, framework, questions, editing=True)
        return Response({'id': t.pk, 'revision': saved.revision})
    if t.creator_id == user.id and t.versions.order_by('-revision').first().id != version.id:
        raise DefinitionChanged({'error':'Refresh and review the current version.'})
    if action == 'share' and t.program_id:
        t.shared_revision = version.revision
    elif action == 'private':
        t.shared_revision = 0
    elif action == 'archive':
        t.archived_by = user
    elif action == 'restore' and t.archived_by_id:
        if user.role != 'admin' and t.archived_by_id != user.id:
            raise PermissionDenied('Only administrators can restore a moderated assessment.')
        t.archived_by = None
    else:
        invalid('Choose an available action.')
    t.save()
    record_action(user, 'template.'+action, 'assessment_template', t.pk, revision=version.revision)
    return Response({'id': t.pk, 'revision': version.revision})
