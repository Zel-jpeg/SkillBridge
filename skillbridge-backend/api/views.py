from .name_formatting import format_person_name
from .placement_drafts import placement_catalog_lock, placement_write_lock
from .placement_scope import current_approvals as allocated_approvals, reactivation_conflict
from .cycle_lifecycle import lifecycle_lock, available as catalog_available, unfinished, release_suggestions
from django.db.models.functions import TruncDate
from rest_framework.throttling import AnonRateThrottle
import requests as http_requests
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
# pyrefly: ignore [missing-import]
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import authenticate
from django.utils import timezone
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Count, Sum, Max, Q, F, Prefetch
from django.db.models.deletion import ProtectedError
from django.utils.dateparse import parse_date, parse_datetime
from django.http import HttpResponse
from django.views.decorators.cache import never_cache
from zoneinfo import ZoneInfo
from .assessment_presentation import assessment_summary, category_percentage, development_text
from .csv_safety import SafeCSVWriter
from .request_validation import parse_boolean, parse_choice_flags, parse_question_fields
from .models import (
    User, Batch, BatchEnrollment, SkillCategory,
    Assessment, Question, AnswerChoice,
    StudentResponse, ResponseAnswer, SkillScore, AssessmentAttemptHistory,
    StudentCompetencyProfile,
    CombinedCategoryScore, CombinedCompetencyProfile,
    Company, Position, PositionRequirement, Recommendation, OJTPlacement,
    RecommendationConfiguration,
)
from .change_events import category_created, notify_changes
from .organization_visibility import batch_visibility_q
from .email_templates import get_instructor_email_html, get_student_enrollment_email_html
from .management_access import managed_batches, managed_assessments, selected_instructor, batch_payload, record_action, assessment_state
from .recommendation_freshness import cached_catalog_fingerprint, catalog_fingerprint, recommendations_stale
from .serializers import UserSerializer
from .recommendation_policy import (api_fields, top_api_fields, order_fields, candidate_order_fields,
                                    coverage_or_legacy, assessment_band, placement_evidence, attach_placement_evidence, report_label)
from .admin_accounts import instructor_payload
from .catalog_validation import company_fields, position_data, position_scope, invalid, tags_value
from .opportunity_scope import (accepts_batch, active_positions, catalog_position_payload,
                                eligible_recommendations, for_programs, position_scope_payload)
from .company_images import CompanyImageChange, company_data, image_fields, cleanup_image
from .assessment_layout import build_question_layout, ordered_choices, ordered_questions
from .student_assessment_order import assessment_numbers, assessment_title
from .attempt_timing import check_attempt_identity, timing, snapshot_timing, mark_expired_for_review, EXPIRY_REVIEW_REASON, EXPIRY_REVIEW_MESSAGE
from .retake_requests import request_snapshot, summary as retake_summary, request_eligible
from .assessment_interruptions import state as interruption_state
from .assessment_progress import current_enrollment, assessment_availability, required_progress, attempt_action
from .assessment_archives import archive_metadata
from .authoring_scope import metadata as authoring_metadata
from .combined_competency import (
    combined_is_unlocked, compatible_scores, ensure_combined, recalculate_combined,
    recalculate_enrolled_students, serialize_combined_scores,
)
from .recommendation_nlp import (
    MODEL_OPTIONS, model_status, normalize_tags, suggest_position_tags, suggest_skill_tags,
    company_address_text, valid_coordinates,
)


INTEGRITY_REASON_DISPLAYS = {
    'interruption_review': 'Repeated or prolonged assessment interruptions require instructor review.',
    'window_lost_focus': 'Assessment window lost focus.',
    'tab_hidden': 'Assessment tab or app was hidden.',
    'fullscreen_exited': 'Fullscreen mode was exited.',
    'restricted_shortcut': 'A restricted keyboard shortcut was used.',
    'page_closed': 'The assessment page was refreshed, closed, or left.',
}
PROJECT_TIMEZONE = ZoneInfo('Asia/Manila')


def serialize_attempt_integrity(response_obj):
    if response_obj is None:
        return {
            'assessment_id': None,
            'attempt_status': None,
            'is_flagged': False,
            'stopped_reason': '',
            'stopped_reason_display': '',
            'stopped_at': None,
            'violation_count': 0,
            'retake_allowed': False,
        }
    return {
        'retake_request': retake_summary(response_obj),
        'assessment_id': response_obj.assessment_id,
        'attempt_status': response_obj.status,
        'is_flagged': response_obj.is_flagged,
        'stopped_reason': response_obj.stopped_reason,
        'stopped_reason_display': response_obj.stopped_reason_display,
        'stopped_at': response_obj.stopped_at,
        'violation_count': response_obj.violation_count,
        'retake_allowed': response_obj.retake_allowed,
        'attempt_started_at': response_obj.started_at.isoformat() if response_obj.started_at else None,
        **({'attempt_timing': timing(response_obj)} if response_obj.started_at and response_obj.expires_at else {}),
    }


def _parse_assessment_datetime(value):
    if not value:
        return None
    if not isinstance(value, str):
        raise ValueError('Invalid datetime')
    parsed = parse_datetime(value)
    if parsed is None:
        raise ValueError('Invalid datetime')
    return timezone.make_aware(parsed, PROJECT_TIMEZONE) if timezone.is_naive(parsed) else parsed


def _question_category_name(value):
    # Taxonomy is shared across staff; created_by is attribution, not ownership.
    if not isinstance(value, str) or len(value.strip()) > 100:
        invalid('category', 'Category must be text with at most 100 characters.')
    name = value.strip()
    if name and SkillCategory.objects.filter(framework__isnull=True).filter(name__iexact=name).count() > 1:
        invalid('category', 'This category name is ambiguous. Ask an administrator to resolve duplicate categories.')
    return name


def _question_error(question):
    """Return the first publication error without persisting an incomplete key."""
    if not (question.get('question_text') or '').strip():
        return 'Question text is required.'
    if not (question.get('category') or '').strip():
        return 'Every question needs a skill category.'
    kind = (question.get('question_type') or 'mcq').lower()
    if kind not in ('mcq', 'truefalse', 'identification'):
        return 'Invalid question type.'
    if kind == 'identification':
        return None if (question.get('correct_answer') or '').strip() else 'Identification needs a grading answer.'
    try:
        parsed_choices = parse_choice_flags(question.get('choices', []))
    except ValueError as exc:
        return str(exc)
    choices = [choice for choice in parsed_choices if isinstance(choice.get('text'), str) and choice['text'].strip()]
    if len(choices) < 2 or sum(choice['is_correct'] for choice in choices) != 1:
        return 'Every choice question needs at least two choices and exactly one correct answer.'
    if kind == 'truefalse' and {choice['text'].strip().lower() for choice in choices} != {'true', 'false'}:
        return 'True/False questions need True and False choices.'
    return None


def _stored_question_error(assessment):
    from .authoring_scope import stored_scope_error
    scope_error = stored_scope_error(assessment)
    if scope_error:
        return scope_error
    from .assessment_authoring import missing_category_error
    questions = list(assessment.questions.select_related('skill_category').prefetch_related('choices')
                     .order_by('question_order', 'id'))
    if not questions:
        return 'Add at least one question before publishing.'
    if error := missing_category_error(question.skill_category.name if question.skill_category else '' for question in questions):
        return error
    for question in questions:
        error = _question_error({
            'question_text': question.question_text,
            'question_type': question.question_type,
            'category': question.skill_category.name if question.skill_category else '',
            'correct_answer': next((c.choice_text for c in question.choices.all() if c.is_correct), ''),
            'choices': [{'text': c.choice_text, 'is_correct': c.is_correct} for c in question.choices.all()],
        })
        if error:
            return error
    return None


def get_qualitative_tag(percentage):
    if percentage >= 90:
        return 'Expert'
    elif percentage >= 75:
        return 'Proficient'
    elif percentage >= 50:
        return 'Competent'
    return 'Beginner'


def serialize_recommendation(recommendation):
    """Stable recommendation payload shared by student/admin/instructor APIs."""
    position = recommendation.position
    company = position.company
    coordinates = valid_coordinates(company.location_lat, company.location_lng)
    requirements = (position.requirements.all() if 'requirements' in getattr(position, '_prefetched_objects_cache', {})
                    else position.requirements.select_related('skill_category').all())
    return {**api_fields(recommendation),
        'id': recommendation.id,
        'position_id': position.id,
        'position': position.title,
        'company': company.name,
        'company_id': company.id,
        **image_fields(company, 'company_'),
        'slots': position.slots_available,
        'match_score': recommendation.match_score,
        'category_score_component': recommendation.category_score_component,
        'nlp_score_component': recommendation.nlp_score_component,
        'location_score_component': recommendation.location_score_component,
        'model_used': recommendation.model_used,
        'distance_km': round(recommendation.distance_km, 1) if recommendation.distance_km is not None else None,
        'lat': coordinates[0] if coordinates else None,
        'lng': coordinates[1] if coordinates else None,
        'address': company_address_text(company.address),
        'tags': list(dict.fromkeys(
            [req.skill_category.name for req in requirements]
            + list(position.tags or [])
        )),
    }


def serialize_competency_profile(profile, include_nlp_text=True):
    if profile is None:
        return None
    return {
        'orientation_label': profile.orientation_label,
        'orientation_summary': profile.orientation_summary,
        **({'competency_profile_text': profile.competency_profile_text} if include_nlp_text else {}),
        'development_suggestions': profile.development_suggestions or [],
        'supporting_categories': profile.supporting_categories or [],
        'generated_at': profile.generated_at,
    }


def serialize_combined_profile(profile, include_nlp_text=True):
    if profile is None:
        return None
    return {
        'orientation_label': profile.orientation_label,
        'orientation_summary': profile.orientation_summary,
        **({'competency_profile_text': profile.competency_profile_text} if include_nlp_text else {}),
        'development_suggestions': profile.development_suggestions or [],
        'supporting_categories': profile.supporting_categories or [],
        'text_generation_version': profile.text_generation_version,
        'active_model': profile.active_model,
        'model_used': profile.model_used,
        'generated_at': profile.generated_at,
        'finalized_at': profile.finalized_at,
    }


def serialize_student_assessment_results(student, batch):
    """Management detail: every assessment keeps its own attempt and score rows."""
    responses = {response.assessment_id: response for response in StudentResponse.objects.filter(
        student=student, assessment__batch=batch,
    )}
    history_by_assessment = {}
    for history in AssessmentAttemptHistory.objects.filter(
        response_id__in=[response.id for response in responses.values()],
    ).select_related('response').order_by('attempt_number'):
        history_by_assessment.setdefault(history.response.assessment_id, []).append({
            'attempt_number': history.attempt_number,
            'status': history.status,
            'started_at': history.started_at,
            'submitted_at': history.submitted_at,
            'stopped_at': history.stopped_at,
            'is_flagged': history.is_flagged,
            'violation_count': history.violation_count,
            'stopped_reason': history.stopped_reason,
            'category_scores': history.category_scores,
            'answers': history.answers,
        })
    scores_by_assessment = {}
    for score in SkillScore.objects.filter(student=student, assessment__batch=batch).select_related('skill_category'):
        scores_by_assessment.setdefault(score.assessment_id, []).append({
            'category_id': score.skill_category_id,
            'category': score.skill_category.name,
            'raw_score': score.raw_score,
            'max_score': score.max_score,
            'percentage': score.percentage,
        })
    return [{
        'id': assessment.id,
        'title': assessment.title,
        'batch_id': assessment.batch_id,
        'publication_status': assessment.publication_status,
        'is_required': assessment.is_required,
        'include_in_competency': assessment.include_in_competency,
        'attempt_status': responses[assessment.id].status if assessment.id in responses else None,
        'response_id': responses[assessment.id].id if assessment.id in responses else None,
        'started_at': responses[assessment.id].started_at if assessment.id in responses else None,
        'attempt_started_at': responses[assessment.id].started_at.isoformat() if assessment.id in responses and responses[assessment.id].started_at else None,
        'attempt_timing': timing(responses[assessment.id]) if assessment.id in responses and responses[assessment.id].started_at and responses[assessment.id].expires_at else None,
        'is_archived': assessment.is_archived,
        'submitted_at': responses[assessment.id].submitted_at if assessment.id in responses else None,
        'retake_allowed': responses[assessment.id].retake_allowed if assessment.id in responses else False,
        'is_flagged': responses[assessment.id].is_flagged if assessment.id in responses else False,
        'violation_count': responses[assessment.id].violation_count if assessment.id in responses else 0,
        'stopped_reason': responses[assessment.id].stopped_reason_display if assessment.id in responses else '',
        'category_scores': scores_by_assessment.get(assessment.id, []),
        'prior_attempts': history_by_assessment.get(assessment.id, []),
    } for assessment in Assessment.objects.filter(batch=batch).order_by('display_order', 'created_at', 'id')]


def management_combined_state(student, batch):
    progress = required_progress(student, batch)
    profile = CombinedCompetencyProfile.objects.filter(student=student, batch=batch).first()
    unlocked = combined_is_unlocked(student, batch, profile=profile, progress=progress)
    evidence_unlocked = unlocked or combined_is_unlocked(student, batch, profile=profile, progress=progress, require_current_ranking=False)
    return {
        **progress,
        'recommendations_locked': not unlocked,
        'competency_locked': not evidence_unlocked,
        'combined_category_scores': serialize_combined_scores(student, batch) if evidence_unlocked else [],
        'combined_competency_profile': serialize_combined_profile(profile) if evidence_unlocked else None,
        'assessment_results': serialize_student_assessment_results(student, batch),
    }, unlocked


def bulk_management_states(students, batch, include_history=True, *, summary_only=False, include_inactive_history=False, catalog_cache=None):
    """Build roster/dashboard state in grouped queries without recalculating NLP."""
    ids = [student.id for student in students]
    review_required = set(BatchEnrollment.objects.filter(student_id__in=ids, batch=batch,
                         profile_review_required=True).values_list('student_id', flat=True))
    assessments = list(Assessment.objects.filter(batch=batch).order_by('display_order', 'created_at', 'id'))
    assessment_ids = [assessment.id for assessment in assessments]
    response_query = StudentResponse.objects.filter(student_id__in=ids, assessment_id__in=assessment_ids)
    score_query = SkillScore.objects.filter(student_id__in=ids, assessment_id__in=assessment_ids)
    profile_query = CombinedCompetencyProfile.objects.filter(student_id__in=ids, batch=batch)
    if summary_only:
        response_query = response_query.only('student_id', 'assessment_id', 'status', 'submitted_at', 'is_flagged', 'retake_allowed')
        score_query = compatible_scores(score_query, batch).only('student_id', 'assessment_id', 'raw_score', 'max_score')
        profile_query = profile_query.only('student_id', 'is_finalized', 'included_assessment_ids', 'ranking_input_fingerprint')
    else:
        score_query = score_query.select_related('skill_category')
    combined_scores = [] if summary_only else (CombinedCategoryScore.objects.filter(student_id__in=ids, batch=batch)
        .select_related('skill_category').order_by('skill_category__name', 'skill_category_id'))
    return assemble_management_states(students, batch, assessments, list(response_query), score_query,
        profile_query, combined_scores, review_required, include_history=include_history,
        summary_only=summary_only, include_inactive_history=include_inactive_history, catalog_cache=catalog_cache)


def assemble_management_states(students, batch, assessments, responses, scores, profiles, category_scores,
                               review_required, *, include_history=False, summary_only=False,
                               include_inactive_history=False, catalog_cache=None, analytics=False):
    """Apply the same completion and visibility rules to preloaded evidence."""
    required_ids = {a.id for a in assessments if a.publication_status == 'published' and a.is_required and a.include_in_competency}
    assessment_by_id = {a.id: a for a in assessments}
    response_map = {(r.student_id, r.assessment_id): r for r in responses}
    responses_by_student = {}
    for response in responses:
        responses_by_student.setdefault(response.student_id, []).append(response)
    histories = {}
    for h in (AssessmentAttemptHistory.objects.filter(response_id__in=[r.id for r in responses]).order_by('attempt_number') if include_history and not summary_only else []):
        histories.setdefault(h.response_id, []).append({
            'attempt_number': h.attempt_number, 'status': h.status, 'started_at': h.started_at,
            'submitted_at': h.submitted_at, 'stopped_at': h.stopped_at, 'is_flagged': h.is_flagged,
            'violation_count': h.violation_count, 'stopped_reason': h.stopped_reason,
            'category_scores': h.category_scores, 'answers': h.answers,
        })
    score_map = {}
    valid_score_ids = set()
    for score in scores:
        if not summary_only and not analytics:
            score_map.setdefault((score.student_id, score.assessment_id), []).append({
                'category_id': score.skill_category_id, 'category': score.skill_category.name,
                'raw_score': score.raw_score, 'max_score': score.max_score, 'percentage': score.percentage,
            })
        if score.max_score > 0 and score.raw_score <= score.max_score:
            if not summary_only and batch.program_id and (
                not batch.framework_id or assessment_by_id[score.assessment_id].framework_id != batch.framework_id
                or score.skill_category.framework_id != batch.framework_id
            ):
                continue
            valid_score_ids.add((score.student_id, score.assessment_id))
    profiles = {p.student_id: p for p in profiles}
    combined_scores = {}
    for score in category_scores:
        combined_scores.setdefault(score.student_id, []).append({
            'category_id': score.skill_category_id, 'category': score.skill_category.name,
            'raw_score': score.raw_score, 'max_score': score.max_score,
            'percentage': score.percentage, 'source_assessment_ids': score.source_assessment_ids,
        })
    catalog = None
    if profiles:
        if catalog_cache is not None:
            catalog = cached_catalog_fingerprint(batch, catalog_cache)
        else:
            catalog = catalog_fingerprint(batch) if batch.program_id else catalog_fingerprint()
    result = {}
    for student in students:
        completed = sum(bool((r := response_map.get((student.id, assessment_id))) and
                             r.status == StudentResponse.STATUS_SUBMITTED and r.submitted_at and not r.is_flagged)
                        for assessment_id in required_ids)
        progress = {'has_required_assessments': bool(required_ids),
                    'all_required_completed': bool(required_ids and completed == len(required_ids)),
                    'completed_required_count': completed, 'total_required_count': len(required_ids),
                    'remaining_required_count': len(required_ids) - completed}
        source_ids = [a.id for a in assessments if a.include_in_competency and a.publication_status in ('published', 'closed') and
                      (r := response_map.get((student.id, a.id))) and r.status == StudentResponse.STATUS_SUBMITTED and
                      r.submitted_at and not r.is_flagged and (student.id, a.id) in valid_score_ids]
        source_ids.sort()
        profile = profiles.get(student.id)
        unlocked = combined_is_unlocked(student, batch, profile=profile, progress=progress, source_ids=source_ids,
                                       catalog=catalog, review_required=student.id in review_required)
        evidence_unlocked = unlocked or combined_is_unlocked(student, batch, profile=profile, progress=progress,
            source_ids=source_ids, review_required=student.id in review_required, require_current_ranking=False)
        if summary_only:
            result[student.id] = ({**progress, 'recommendations_locked': not unlocked, 'competency_locked': not evidence_unlocked,
                'assessment_results': [{'id': r.assessment_id, 'attempt_status': r.status,
                    'is_flagged': r.is_flagged, 'retake_allowed': r.retake_allowed}
                    for r in responses_by_student.get(student.id, [])]}, unlocked)
            continue
        historical = include_inactive_history and not student.is_active
        if historical:
            unlocked = False
        individual = []
        for assessment in assessments:
            response = response_map.get((student.id, assessment.id))
            attempt = {
                'id': assessment.id,
                'attempt_status': response.status if response else None,
                'submitted_at': response.submitted_at if response else None,
                'retake_allowed': response.retake_allowed if response else False,
                'is_flagged': response.is_flagged if response else False,
            }
            if not analytics:
                attempt.update({
                    'title': assessment.title,
                    'batch_id': assessment.batch_id,
                    'is_archived': assessment.is_archived,
                    'publication_status': assessment.publication_status,
                    'is_required': assessment.is_required,
                    'include_in_competency': assessment.include_in_competency,
                    'response_id': response.id if response else None,
                    'started_at': response.started_at if response else None,
                    'attempt_started_at': response.started_at.isoformat() if response and response.started_at else None,
                    'attempt_timing': timing(response) if response and response.started_at and response.expires_at else None,
                    'violation_count': response.violation_count if response else 0,
                    'stopped_reason': response.stopped_reason_display if response else '',
                    'category_scores': score_map.get((student.id, assessment.id), []),
                    'prior_attempts': histories.get(response.id, []) if response else [],
                })
            individual.append(attempt)
        result[student.id] = ({**progress, 'recommendations_locked': not unlocked, 'competency_locked': not evidence_unlocked,
                              'combined_category_scores': combined_scores.get(student.id, []) if evidence_unlocked or historical else [],
                              'combined_competency_profile': serialize_combined_profile(profile) if not analytics and (evidence_unlocked or historical) else None,
                              'assessment_results': individual}, unlocked)
    return result


def admin_current_management_states(students, **state_options):
    """Group system-wide oversight by active batch instead of querying per student."""
    student_by_id = {student.id: student for student in students}
    current = {}
    for enrollment in (BatchEnrollment.objects.filter(student_id__in=student_by_id, batch__status='active')
                       .select_related('batch', 'batch__instructor').defer('batch__closeout_snapshots').order_by('student_id', '-enrolled_at', '-id')):
        current.setdefault(enrollment.student_id, enrollment)
    grouped = {}
    for student_id, enrollment in current.items():
        grouped.setdefault(enrollment.batch_id, {'batch': enrollment.batch, 'students': []})['students'].append(student_by_id[student_id])
    states, catalogs = {}, {}
    for group in grouped.values():
        for student_id, state in bulk_management_states(group['students'], group['batch'], catalog_cache=catalogs, **state_options).items():
            states[student_id] = state
    return current, states


def current_recommendations():
    """Only final, batch-scoped recommendations count as current reporting data."""
    candidates = list(eligible_recommendations(Recommendation.objects.filter(
        is_current=True, batch__status='active',
    )).select_related('student', 'batch'))
    grouped = {}
    for recommendation in candidates:
        entry = grouped.setdefault(recommendation.batch_id, {'batch': recommendation.batch, 'students': {}})
        entry['students'][recommendation.student_id] = recommendation.student
    unlocked, catalogs = {}, {}
    for group in grouped.values():
        states = bulk_management_states(list(group['students'].values()), group['batch'], catalog_cache=catalogs)
        unlocked.update({(student_id, group['batch'].id): state[1] for student_id, state in states.items()})
    ids = []
    for recommendation in candidates:
        key = (recommendation.student_id, recommendation.batch_id)
        if unlocked.get(key, False):
            ids.append(recommendation.id)
    return Recommendation.objects.filter(id__in=ids)


def latest_competency_profiles(student_ids, assessment=None, batch=None):
    queryset = StudentCompetencyProfile.objects.filter(student_id__in=student_ids)
    if assessment is not None:
        queryset = queryset.filter(assessment=assessment)
    if batch is not None:
        queryset = queryset.filter(assessment__batch=batch)
    result = {}
    for profile in queryset.order_by('student_id', '-generated_at', '-id'):
        result.setdefault(profile.student_id, profile)
    return result


class LoginRateThrottle(AnonRateThrottle):
    scope = 'login'

    def get_cache_key(self, request, view):
        # Password guessing stays bounded even with a valid existing JWT.
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


import os

def send_instructor_email(user, subject, body, html_body=None, **options):
    from .email_service import queue_email
    return queue_email(user, subject, body, html_body, **options)


# ════════════════════════════════════════════════════════════════════════════
# AUTH
# ════════════════════════════════════════════════════════════════════════════

# ── POST /api/auth/login/ ─────────────────────────────────────────
@api_view(['POST'])
@permission_classes([AllowAny])
@transaction.atomic
def login(request):
    throttle = LoginRateThrottle()
    if not throttle.allow_request(request, None):
        return Response(
            {'error': 'Too many login attempts. Please wait a minute and try again.'},
            status=status.HTTP_429_TOO_MANY_REQUESTS
        )

    if not isinstance(request.data, dict):
        return Response({'error': 'Sign-in details must be an object.'}, status=400)
    email = request.data.get('email', '')
    password = request.data.get('password', '')
    if not isinstance(email, str) or not isinstance(password, str):
        return Response({'error': 'Email and password must be text.'}, status=400)
    if len(email) > 254 or len(password) > 4096:
        return Response({'error': 'Sign-in input exceeds the supported length.'}, status=400)
    email = email.strip().lower()

    if not email or not password:
        return Response(
            {'error': 'Email and password are required.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    user = authenticate(request, username=email, password=password, lock_account=True)

    if user is None:
        return Response(
            {'error': 'Invalid credentials.'},
            status=status.HTTP_401_UNAUTHORIZED
        )

    requested_role = request.data.get('portal')
    if (requested_role == 'admin' and user.role != 'admin') or (requested_role == 'member' and user.role == 'admin'):
        return Response({'error': 'Use the sign-in page for your account.'}, status=403)
    if user.sign_in_method != 'manual':
        return Response({'error': 'google_required', 'message': 'Students and instructors sign in with their DNSC Google account.'}, status=403)
    if user.role != 'admin':
        from .account_credentials import FIRST_LOGIN_LIFETIME, account_eligible, issue, clear_challenges
        if not account_eligible(user):
            return Response({'error': 'Invalid credentials.'}, status=401)
        if not user.email_verified_at:
            return Response({'error': 'Verify your registration email before signing in.'}, status=403)
        if user.temporary_password_until is not None:
            if user.temporary_password_until <= timezone.now():
                return Response({'error': 'Your temporary password expired. Ask staff to reissue your invitation.'}, status=403)
            clear_challenges(user, ('first-password',))
            _, token = issue(user, 'first-password', FIRST_LOGIN_LIFETIME)
            return Response({'password_change_token': token})

    record_action(user, 'account.sign_in', 'user', user.pk, activity_description='Signed in')
    refresh = RefreshToken.for_user(user)
    return Response({
        'access':  str(refresh.access_token),
        'refresh': str(refresh),
        'user':    UserSerializer(user).data,
    })


# ── POST /api/auth/refresh/ ───────────────────────────────────────
@api_view(['POST'])
@permission_classes([AllowAny])
def refresh(request):
    token = request.data.get('refresh') if isinstance(request.data, dict) else None
    if not isinstance(token, str) or not token or len(token) > 8192:
        return Response({'error': 'Refresh token required.'}, status=400)
    from .authentication import AccountJWTAuthentication
    from rest_framework_simplejwt.exceptions import TokenError
    from rest_framework.exceptions import AuthenticationFailed
    try:
        r = RefreshToken(token)
        user = AccountJWTAuthentication().get_user(r)
        if user.role not in ('admin', 'instructor', 'student'):
            raise ValueError('Unsupported role')
        if user.role in ('student', 'instructor') and not user.is_approved:
            raise ValueError('Approval revoked')
        if user.role == 'student' and not BatchEnrollment.objects.filter(student=user).exists():
            raise ValueError('Enrollment revoked')
        access = r.access_token
        # Renewal does not extend the original seven-day session boundary.
        access['exp'] = min(access['exp'], r['exp'])
        return Response({'access': str(access)})
    except DatabaseError:
        return Response({'error': 'Session renewal is temporarily unavailable. Please try again.'}, status=503)
    except (TokenError, AuthenticationFailed, ValueError, KeyError, TypeError):
        return Response({'error': 'Invalid or expired token.'}, status=401)


# ── GET /api/auth/me/ ─────────────────────────────────────────────
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def me(request):
    return Response(UserSerializer(request.user).data)


def _google_userinfo(access_token):
    # Keep the existing browser access-token flow, but bind the Google token to
    # this application's OAuth client before using it as an identity credential.
    from django.conf import settings
    if not settings.GOOGLE_OAUTH_CLIENT_ID:
        return None
    try:
        checked = http_requests.get(
            'https://oauth2.googleapis.com/tokeninfo',
            params={'access_token': access_token},
            timeout=(3.05, 10), allow_redirects=False,
        )
        if checked.status_code != 200:
            return checked
        metadata = checked.json()
        if not isinstance(metadata, dict):
            return None
        audience = metadata.get('aud', metadata.get('audience'))
        expiry = metadata.get('expires_in')
        if (audience != settings.GOOGLE_OAUTH_CLIENT_ID or
                metadata.get('azp', metadata.get('issued_to', audience)) != settings.GOOGLE_OAUTH_CLIENT_ID or
                isinstance(expiry, bool) or not isinstance(expiry, (str, int)) or
                not str(expiry).isdigit() or int(expiry) <= 0):
            denied = http_requests.Response()
            denied.status_code = 401
            return denied
        return http_requests.get(
            'https://www.googleapis.com/oauth2/v3/userinfo',
            headers={'Authorization': f'Bearer {access_token}'},
            timeout=(3.05, 10), allow_redirects=False,
        )
    except (http_requests.RequestException, ValueError, TypeError):
        return None


def _verified_google_identity(data):
    """Validate local payload and provider identity without trusting client claims."""
    if not isinstance(data, dict) or not isinstance(data.get('token'), str) or not data['token'].strip() or len(data['token']) > 8192:
        return None, Response({'error': 'A Google access token is required.'}, status=400)
    provider = _google_userinfo(data['token'])
    if provider is None or provider.status_code not in (200, 400, 401, 403):
        return None, Response({'error': 'Google sign-in is temporarily unavailable. Please try again.'}, status=503)
    if provider.status_code != 200:
        return None, Response({'error': 'Invalid token'}, status=401)
    try:
        identity = provider.json()
    except (ValueError, TypeError):
        identity = None
    if not isinstance(identity, dict) or not isinstance(identity.get('email'), str):
        return None, Response({'error': 'Google sign-in returned an invalid identity. Please try again.'}, status=503)
    email = identity['email'].strip().lower()
    if not email.endswith('@dnsc.edu.ph') or len(email) > 254 or email.count('@') != 1 or not email.split('@')[0] or any(char.isspace() for char in email):
        return None, Response({'error': 'not_dnsc'}, status=403)
    if identity.get('email_verified') is not True:
        return None, Response({'error': 'email_unverified', 'message': 'Verify your DNSC Google email before signing in.'}, status=403)
    if identity.get('hd') != 'dnsc.edu.ph':
        return None, Response({'error': 'not_dnsc'}, status=403)
    name, photo = identity.get('name') or email.split('@')[0], identity.get('picture') or ''
    if not isinstance(name, str) or len(name) > 255 or not isinstance(photo, str):
        return None, Response({'error': 'Google sign-in returned an invalid identity. Please try again.'}, status=503)
    subject = identity.get('sub')
    if subject is not None and (not isinstance(subject, str) or not 1 <= len(subject) <= 255):
        return None, Response({'error': 'Google sign-in returned an invalid identity. Please try again.'}, status=503)
    return {'email': email, 'name': name, 'picture': photo, 'subject': subject}, None


def _update_google_profile(user, provider_name, photo_url):
    """Keep reviewed student names authoritative while refreshing Google photos."""
    user.photo_url = photo_url or ''
    update_fields = ['photo_url']
    if user.role != 'student' or not (user.name or '').strip():
        user.name = format_person_name(provider_name) if user.role == 'student' else provider_name
        update_fields.append('name')
    user.save(update_fields=update_fields)


# ── POST /api/auth/google/ ────────────────────────────────────────
@api_view(['POST'])
@permission_classes([AllowAny])
@notify_changes('identity')
@transaction.atomic
def google_login(request):
    identity, error = _verified_google_identity(request.data)
    if error is not None:
        return error
    email, name, photo_url = identity['email'], identity['name'], identity['picture']

    try:
        user = User.objects.select_for_update().get(email=email)
    except User.DoesNotExist:
        return Response(
            {'error': 'role_selection_required', 'email': email, 'name': name},
            status=status.HTTP_403_FORBIDDEN
        )

    if not user.is_active:
        return Response({'error': 'account_disabled', 'message': 'This account is inactive. Contact your system administrator.'}, status=403)
    if user.role == 'admin':
        return Response({'error': 'admin_password_required', 'message': 'Administrators sign in with their individual password.'}, status=403)
    if user.sign_in_method != 'google':
        return Response({'error': 'manual_required', 'message': 'This account uses manual sign-in.'}, status=403)
    subject = identity['subject']
    if user.google_subject and user.google_subject != subject:
        return Response({'error': 'google_identity_changed', 'message': 'Ask staff to review your Google sign-in.'}, status=403)

    if user.role == 'instructor' and not user.is_approved:
        return Response({'error': 'pending'}, status=status.HTTP_403_FORBIDDEN)
    if user.role == 'student':
        # Student must be approved AND enrolled by instructor first.
        if not user.is_approved:
            return Response({'error': 'student_pending'}, status=status.HTTP_403_FORBIDDEN)
        has_enrollment = BatchEnrollment.objects.filter(student=user).exists()
        if not has_enrollment:
            return Response({'error': 'student_not_enrolled'}, status=status.HTTP_403_FORBIDDEN)

    if subject and not user.google_subject:
        try:
            with transaction.atomic():
                user.google_subject = subject
                user.save(update_fields=['google_subject'])
        except IntegrityError:
            return Response({'error': 'google_identity_changed', 'message': 'Ask staff to review your Google sign-in.'}, status=403)
    _update_google_profile(user, name, photo_url)
    record_action(user, 'account.sign_in', 'user', user.pk, activity_description='Signed in')
    refresh = RefreshToken.for_user(user)
    return Response({
        'access':  str(refresh.access_token),
        'refresh': str(refresh),
        'user':    UserSerializer(user).data,
    })


@api_view(['POST'])
@permission_classes([AllowAny])
@notify_changes('identity')
def register_role(request):
    if not isinstance(request.data, dict) or request.data.get('role') not in ('student', 'instructor'):
        return Response({'error': 'Invalid role'}, status=400)
    role = request.data['role']
    identity, error = _verified_google_identity(request.data)
    if error is not None:
        return error
    email, name, photo_url = identity['email'], identity['name'], identity['picture']

    existing = User.objects.filter(email=email).first()
    if existing:
        if not existing.is_active:
            return Response({'error': 'account_disabled'}, status=403)
        if existing.role != 'admin' and existing.sign_in_method != 'google':
            return Response({'error': 'manual_required', 'message': 'This account uses manual sign-in.'}, status=403)
        if existing.google_subject and existing.google_subject != identity['subject']:
            return Response({'error': 'google_identity_changed', 'message': 'Ask staff to review your Google sign-in.'}, status=403)
        if existing.role != 'admin':
            _update_google_profile(existing, name or existing.name, photo_url)
        return Response({
            'ok': True,
            'already_exists': True,
            'id': existing.id,
            'role': existing.role,
            'is_approved': existing.is_approved,
        })

    user = User.objects.create(
        email=email,
        name=format_person_name(name or email.split('@')[0]) if role == 'student' else name or email.split('@')[0],
        role=role,
        photo_url=photo_url,
        is_approved=False,
        is_active=True,
    )
    user.set_unusable_password()
    user.save(update_fields=['password'])

    return Response({
        'ok': True,
        'id': user.id,
        'role': user.role,
        'is_approved': user.is_approved,
        'message': 'Account created and pending approval/enrollment.',
    }, status=201)


# ════════════════════════════════════════════════════════════════════════════
# STUDENT
# ════════════════════════════════════════════════════════════════════════════

# ── PATCH /api/students/me/profile/ ──────────────────────────────
@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
@notify_changes('student')
@lifecycle_lock
def student_profile(request):
    user = request.user
    if user.role != 'student':
        return Response({'error': 'Not a student'}, status=status.HTTP_403_FORBIDDEN)

    from .profile_validation import profile_data
    try:
        with transaction.atomic():
            enrollment = current_enrollment(user)
            if enrollment:
                Batch.objects.select_for_update().get(pk=enrollment.batch_id)
            user = User.objects.select_for_update().get(pk=user.pk)
            changes = profile_data(request.data, user)
            enrollment = current_enrollment(user)
            refresh_combined = bool(changes and enrollment and combined_is_unlocked(user, enrollment.batch))
            for field, value in changes.items():
                setattr(user, field, value)
            if changes:
                user.save(update_fields=list(changes))
                if refresh_combined:
                    recalculate_combined(user, enrollment.batch)
    except IntegrityError:
        # A concurrent request may claim a school ID after pre-validation.
        return Response({'error': 'Profile identity conflicts with an existing record. Check your student ID.',
                         'field': 'studentId'}, status=409)

    return Response(UserSerializer(user).data)


# ── GET /api/students/me/ ─────────────────────────────────────────
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_me(request):
    user = request.user
    if user.role != 'student':
        return Response({'error': 'Not a student'}, status=status.HTTP_403_FORBIDDEN)

    # Get the student's current active batch enrollment
    enrollment = current_enrollment(user)

    active_assessment = None
    if enrollment:
        numbers = assessment_numbers(user, enrollment.batch)
        assessment = None
        for candidate in sorted(Assessment.objects.filter(
            batch=enrollment.batch, publication_status='published', is_required=True,
        ).select_related('batch'), key=lambda item: numbers.get(item.id, float('inf'))):
            if assessment_availability(candidate) != 'available':
                continue
            attempt = StudentResponse.objects.filter(student=user, assessment=candidate).first()
            if not attempt or attempt.status != StudentResponse.STATUS_SUBMITTED or attempt.retake_allowed:
                assessment = candidate
                break
        if assessment:
            active_assessment = {
                'id':               assessment.id,
                'title':            assessment_title(numbers, assessment.id),
                'duration_minutes': assessment.duration_minutes,
            }

    # Check submission status
    latest_response = (
        StudentResponse.objects
        .filter(student=user, assessment__batch=enrollment.batch if enrollment else None)
        .order_by('-started_at', '-id')
        .first()
    )

    if enrollment:
        _, progress, unlocked = ensure_combined(user, enrollment.batch)
    else:
        progress, unlocked = None, False
    has_submitted  = bool(progress and progress['all_required_completed'] and progress['total_required_count'])
    retake_allowed = latest_response.retake_allowed if latest_response else False
    approved_placement = _approved_student_placement(user.id)
    from .student_batch_history import previous_batches

    return Response({
        **UserSerializer(user).data,
        'has_submitted':      has_submitted,
        'has_previous_batches': previous_batches(user, enrollment).exists(),
        'profile_review_required': bool(enrollment and enrollment.profile_review_required),
        'profile_confirmed_at': enrollment.profile_confirmed_at if enrollment else None,
        'retake_allowed':     retake_allowed,
        'recommendations_locked': not unlocked,
        **serialize_attempt_integrity(latest_response),
        'active_assessment':  active_assessment,
        **(progress or {'has_required_assessments': False, 'all_required_completed': False, 'completed_required_count': 0,
                        'total_required_count': 0, 'remaining_required_count': 0}),
        'batch':              {
            'id':   enrollment.batch.id,
            'name': enrollment.batch.name,
        } if enrollment else None,
        # Students only receive their finalized placement. Removed/rejected
        # history remains internal to coordinators and instructors.
        'placement': _serialize_placement_visibility(approved_placement),
    })


# ════════════════════════════════════════════════════════════════════════════
# SKILL CATEGORIES  (shared: instructor + admin)
# ════════════════════════════════════════════════════════════════════════════

# ── GET /api/categories/   POST /api/categories/ ─────────────────
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@notify_changes('taxonomy')
def categories(request):
    if request.method == 'GET':
        cats = SkillCategory.objects.filter(framework__isnull=True).all().order_by('name')
        return Response([{
            'id': c.id, 'name': c.name, 'description': c.description, 'tags': c.tags or []
        } for c in cats])

    # POST — create new category (instructor or admin only)
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)

    name, description, tags = _skill_data(request.data, allow_blank_description=True)
    if not description:
        existing = SkillCategory.objects.filter(framework__isnull=True, name__iexact=name).order_by('pk').first()
        if existing is None:
            invalid('description', 'Enter a description for this skill.')
        return Response({'id': existing.id, 'name': existing.name, 'tags': existing.tags or [], 'created': False})

    cat, created = SkillCategory.objects.filter(framework__isnull=True).get_or_create(
        name__iexact=name,
        defaults={
            'name': name,
            'description': description,
            'tags': tags,
            'created_by': request.user,
        }
    )
    return Response(
        {'id': cat.id, 'name': cat.name, 'tags': cat.tags or [], 'created': created},
        status=201 if created else 200
    )


# ── POST /api/categories/suggest/ ────────────────────────────────
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def suggest_category_view(request):
    """
    NLP Touchpoint 1: TF-IDF category suggestion.
    Body: { "question_text": "..." }
    Returns: { "suggested_category": "Database" } or null
    """
    from .scoring import suggest_category
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)
    if not isinstance(request.data, dict):
        return Response({'error': 'Expected an object.', 'field': 'question_text'}, status=400)
    question_text = request.data.get('question_text', '')
    if not isinstance(question_text, str):
        return Response({'error': 'Question text must be text.', 'field': 'question_text'}, status=400)
    question_text = question_text.strip()
    if not question_text:
        return Response({'suggested_category': None})

    cats = list(SkillCategory.objects.filter(framework__isnull=True).all())
    suggestion = suggest_category(question_text, cats)
    return Response({'suggested_category': suggestion})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def suggest_tags_view(request):
    """Suggest editable tags without persisting or overwriting saved tags."""
    from .competency_assistance import TAG_SUGGESTION_LIMIT, description_tags, skill_tag_suggestions

    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)

    if not isinstance(request.data, dict):
        return Response({'error': 'Expected an object.', 'field': 'type'}, status=400)
    tag_type = request.data.get('type')
    for field in ('name', 'description', 'title'):
        if field in request.data and not isinstance(request.data[field], str):
            return Response({'error': f'{field} must be text.', 'field': field}, status=400)
    description = request.data.get('description', '').strip()
    if len(description) > 2000:
        return Response({'error': 'Description must contain at most 2000 characters.', 'field': 'description'}, status=400)
    if tag_type == 'skill':
        name = request.data.get('name', '').strip()
        categories = SkillCategory.objects.filter(framework__isnull=True) if request.user.role == 'admin' else ()
        extracted, reused = skill_tag_suggestions(name, description, categories)
        return Response({'suggested_tags': normalize_tags(extracted + reused + suggest_skill_tags(name),
                                                         limit=TAG_SUGGESTION_LIMIT)})
    if tag_type == 'position':
        title = request.data.get('title', '').strip()
        extracted = description_tags(title, description)
        if request.data.get('description_only') is True:
            return Response({'suggested_tags': extracted})
        from .catalog_validation import requirements_value
        requirements = [{'name': category.name, 'percentage': percentage, 'tags': category.tags}
                        for category, percentage in requirements_value(request.data.get('requirements', {}))]
        return Response({'suggested_tags': normalize_tags(extracted + suggest_position_tags(title, requirements), limit=16)})
    return Response({'error': 'type must be skill or position'}, status=400)


def _nlp_config_payload(config, include_status=False, verify=False):
    active_model = RecommendationConfiguration.effective_model(config.active_model)
    options = []
    for model_id, metadata in MODEL_OPTIONS.items():
        option = {'id': model_id, **metadata}
        if include_status:
            option.update(model_status(model_id, verify=verify))
        options.append(option)
    return {
        'active_model': active_model,
        'active_model_label': MODEL_OPTIONS[active_model]['label'],
        'default_model': 'spacy_md',
        'models': options,
        'updated_at': config.updated_at,
    }


@api_view(['GET', 'PATCH'])
@permission_classes([IsAuthenticated])
@notify_changes('configuration')
def admin_nlp_configuration(request):
    if request.user.role != 'admin':
        return Response({'error': 'Admins only'}, status=403)
    # Merely inspecting model availability must not create configuration rows.
    config = RecommendationConfiguration.objects.filter(pk=1).first() or RecommendationConfiguration(active_model='spacy_md')
    if request.method == 'GET':
        return Response(_nlp_config_payload(config, include_status=True,
            verify=request.query_params.get('verify') == '1'))

    model_id = request.data.get('active_model') if isinstance(request.data, dict) else None
    if not isinstance(model_id, str) or model_id not in MODEL_OPTIONS:
        return Response({'error': 'Unsupported NLP model.'}, status=400)
    readiness = model_status(model_id, verify=True)
    if not readiness['verified']:
        return Response({'error': readiness['error'], 'model': model_id}, status=409)
    config = RecommendationConfiguration.get_active()
    config.active_model = model_id
    config.updated_by = request.user
    config.save(update_fields=['active_model', 'updated_by', 'updated_at'])
    payload = _nlp_config_payload(config, include_status=True)
    next(option for option in payload['models'] if option['id'] == model_id).update(readiness)
    payload['message'] = 'Active NLP model updated. Refresh saved recommendations in OJT Placements when ready.'
    return Response(payload)


# ════════════════════════════════════════════════════════════════════════════
# INSTRUCTOR — Batches
# ════════════════════════════════════════════════════════════════════════════

# ── GET /api/instructor/batches/   POST /api/instructor/batches/ ─
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@notify_changes('batch')
@transaction.atomic
def instructor_batches(request):
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)

    if request.method == 'GET':
        batches = managed_batches(request.user)
        batches = batches.select_related('instructor', 'institute', 'program__institute').annotate(enrolled_total=Count('enrollments')).order_by('-created_at')
        return Response([batch_payload(b, b.enrolled_total) for b in batches])

    # POST — create batch
    from .program_scope import active_program, require_owner_assignment
    if not request.user.is_active or (request.user.role == 'instructor' and not request.user.is_approved):
        return Response({'error': 'Forbidden'}, status=403)
    if not isinstance(request.data, dict) or set(request.data) - {'name', 'program_id', 'instructor_id'}:
        return Response({'error': 'Provide only name, program_id and instructor_id.'}, status=400)
    name = request.data.get('name', '')
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
        return Response({'error': 'Batch name must be text with 1 to 100 characters.', 'field': 'name'}, status=400)

    program = active_program(request.user, request.data.get('program_id'), lock=True)
    if request.user.role == 'instructor' and 'instructor_id' in request.data and (
            type(request.data['instructor_id']) is not int or request.data['instructor_id'] != request.user.id):
        return Response({'error': 'You can create batches only for yourself.'}, status=403)
    owner = selected_instructor(request.data.get('instructor_id') if request.user.role == 'admin' else request.user.id)
    require_owner_assignment(owner, program)
    batch = Batch.objects.create(name=name.strip(), instructor=owner, created_by=request.user,
                                 program=program, institute=program.institute)
    record_action(request.user, 'batch.create', 'batch', batch.id, batch.id, instructor_id=owner.id)
    return Response(batch_payload(batch, 0), status=201)


def _enrollment_request(request, batch_id, preview=False):
    import uuid
    from .enrollment_import import review_rows, summary, review_token, verify_token, confirm_rows, digest
    from .email_outbox import email_storage_ready
    from .email_progress import snapshot
    from .models import EmailCommand, EmailNotice
    if not request.user.is_active or request.user.role not in ('instructor', 'admin') or (
            request.user.role == 'instructor' and not request.user.is_approved):
        return Response({'error': 'Forbidden'}, status=403)
    if not isinstance(request.data, dict):
        return Response({'error': 'Provide a JSON object with student rows.'}, status=400)
    batches = managed_batches(request.user).filter(status='active')
    if not preview:
        # Keep authorization/activity stable through the confirmed write, even
        # if another admin archives or reassigns the target batch concurrently.
        batches = batches.select_for_update(of=('self',))
    batch = batches.select_related('instructor').filter(pk=batch_id).first()
    if batch is None:
        return Response({'error': 'Active batch not found'}, status=404)
    from .program_scope import enrollment_context
    enrollment_context(batch, request.user, lock=not preview)
    items = request.data.get('students')
    email_mode = request.data.get('email_mode', 'now')
    if email_mode not in ('now', 'later'):
        return Response({'error': 'Choose Send now or Send later.'}, status=400)
    if preview:
        try:
            rows = review_rows(items, batch)
        except ValueError as error:
            return Response({'error': str(error)}, status=400)
        return Response({'rows': rows, 'summary': summary(rows),
                         'review_token': review_token(rows, batch, request.user)})
    try:
        request_id = uuid.UUID(request.data['request_id']) if 'request_id' in request.data else uuid.uuid4()
    except (ValueError, TypeError, AttributeError):
        return Response({'error': 'Provide a valid enrollment request ID.'}, status=400)
    storage_ready = email_storage_ready()
    command_digest = digest([batch_id, 'enrollment', items, email_mode])
    if storage_ready:
        previous = EmailCommand.objects.filter(pk=request_id).first()
        if previous:
            if previous.actor_id != request.user.pk or previous.digest != command_digest:
                return Response({'error': 'This request ID is already in use.'}, status=409)
            return Response(previous.result)
    if not verify_token(request.data.get('review_token'), items, batch, request.user):
        return Response({'error': 'Preview the current rows before confirming. Reviews expire after 30 minutes.'}, status=400)
    if any(row.get('status') == 'ready' and row.get('login_method') == 'manual' for row in items):
        from .account_credentials import account_mail_available
        if not account_mail_available():
            return Response({'error': 'Manual invitations are currently unavailable.'}, status=503)
    def notify(student, enrollment_id):
        from .email_outbox import enrollment_content
        enrollment = BatchEnrollment.objects.get(pk=enrollment_id)
        subject, body, html = enrollment_content(student, batch)
        saved = send_instructor_email(student, subject, body, html, enrollment=enrollment,
                                      actor=request.user, held=email_mode == 'later',
                                      key=f'enrollment:{enrollment_id}:initial', notify_change=False)
        return ('held' if email_mode == 'later' else 'queued') if saved else False
    rows = confirm_rows(items, batch, notify)
    record_action(request.user, 'enrollment.confirm', 'batch', batch.id, batch.id,
                  enrolled_count=sum(row['status'] == 'enrolled' for row in rows))
    from .notifications import notify_users
    for row in rows:
        if row['status'] != 'enrolled':
            continue
        activity = record_action(
            request.user, 'enrollment.activated', 'student', row['id'], batch.pk,
            activity_description='Enrolled student in an OJT batch',
            activity_key=f'enrollment-activated:{row["enrollment_id"]}',
        )
        notify_users([row['id']], source_key=f'enrollment:{row["enrollment_id"]}', kind='enrollment',
                     title='You were enrolled in an OJT batch', destination='/student/dashboard',
                     batch_id=batch.pk, activity=activity, live=False)
    result = {'rows': rows, 'summary': summary(rows), 'request_id': str(request_id),
              'enrolled': [r for r in rows if r['status'] == 'enrolled']}
    if storage_ready:
        enrolled_ids = [row['enrollment_id'] for row in result['enrolled']]
        notices = list(EmailNotice.objects.filter(enrollment_id__in=enrolled_ids).filter(
            Q(key__in=[f'enrollment:{pk}:initial' for pk in enrolled_ids]) | Q(key__startswith='private-account:'),
        ).only('id'))
        if enrolled_ids:
            result['email_group'] = snapshot(notices, source='enrollment', missing=len(enrolled_ids) - len(notices))
        EmailCommand.objects.create(id=request_id, actor=request.user, batch_id_snapshot=batch.pk,
                                    digest=command_digest, result=result)
    return Response(result)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def instructor_batch_enroll_preview(request, batch_id):
    return _enrollment_request(request, batch_id, preview=True)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('batch')
@transaction.atomic
@lifecycle_lock
def instructor_batch_enroll(request, batch_id):
    return _enrollment_request(request, batch_id)


# ── POST /api/instructor/batches/{id}/archive/ ───────────────────
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('batch')
@transaction.atomic
@lifecycle_lock
def instructor_batch_archive(request, batch_id):
    """Mark a batch as archived (read-only). Only the owning instructor can do this."""
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)
    try:
        batch = managed_batches(request.user).select_for_update().get(id=batch_id)
    except Batch.DoesNotExist:
        return Response({'error': 'Batch not found'}, status=404)
    if batch.status == 'archived':
        return Response({'id': batch.id, 'status': 'archived', 'archived_at': batch.archived_at, 'idempotent': True})
    # Submission holds its assessment lock until profiles and combined evidence
    # finish. Archive must not freeze a half-finalized result.
    list(Assessment.objects.select_for_update().filter(batch=batch).order_by('id'))
    if unfinished(batch).exists():
        return Response({'error': 'Resolve unfinished assessment attempts before archiving this batch.'}, status=409)
    if StudentResponse.objects.filter(assessment__batch=batch).filter(Q(retake_request_status='pending') | Q(retake_allowed=True)).exists():
        return Response({'error': 'Resolve pending or approved retakes before archiving this batch.'}, status=409)
    release_suggestions(request.user, batch_id=batch.pk)
    batch.status      = 'archived'
    batch.archived_at = timezone.now()
    batch.save(update_fields=['status', 'archived_at'])
    recalculate_enrolled_students(batch)
    record_action(request.user, 'batch.archive', 'batch', batch.id, batch.id)
    return Response({'id': batch.id, 'status': 'archived', 'archived_at': batch.archived_at})


# ── POST /api/instructor/batches/{id}/unarchive/ ─────────────────
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('batch')
@transaction.atomic
@lifecycle_lock
def instructor_batch_unarchive(request, batch_id):
    """Mark a batch as active. Only the owning instructor can do this."""
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)
    try:
        batch = managed_batches(request.user).select_for_update().get(id=batch_id)
    except Batch.DoesNotExist:
        return Response({'error': 'Batch not found'}, status=404)
    if batch.status == 'active':
        return Response({'id': batch.id, 'status': 'active', 'archived_at': None, 'idempotent': True})
    conflicts = BatchEnrollment.objects.filter(batch__status='active', student_id__in=
        BatchEnrollment.objects.filter(batch=batch).values('student_id')).exclude(batch=batch).exists()
    if conflicts:
        return Response({'error': 'Some students already have another active batch. Resolve those enrollments before reactivating this batch.'}, status=409)
    conflict = reactivation_conflict(batch)
    if conflict:
        return Response({'error': conflict}, status=409)
    batch.status      = 'active'
    batch.archived_at = None
    batch.save(update_fields=['status', 'archived_at'])
    recalculate_enrolled_students(batch)
    record_action(request.user, 'batch.reactivate', 'batch', batch.id, batch.id)
    return Response({'id': batch.id, 'status': 'active', 'archived_at': None})


# ── PATCH /api/instructor/students/{id}/retake/ ──────────────────
@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
@notify_changes('attempt')
@transaction.atomic
@lifecycle_lock
def instructor_student_retake(request, student_id):
    """Approve a specific attempt; legacy omission works only when unambiguous."""
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)
    try:
        retake_allowed = parse_boolean(request.data['retake_allowed'], 'retake_allowed') if 'retake_allowed' in request.data else None
    except ValueError as exc:
        return Response({'error': str(exc), 'field': 'retake_allowed'}, status=400)
    assessment_id = request.data.get('assessment_id')
    if assessment_id is not None:
        try:
            assessment_id = int(assessment_id)
        except (TypeError, ValueError):
            return Response({'error': 'Invalid assessment_id'}, status=400)
    attempts = StudentResponse.objects.filter(student_id=student_id, submitted_at__isnull=False).select_related('assessment')
    if assessment_id is not None:
        attempts = attempts.filter(assessment_id=assessment_id)
    elif attempts.count() != 1:
        return Response({'error': 'assessment_id is required when the student has multiple or no finalized attempts'}, status=409)
    attempt = attempts.first()
    if attempt is None:
        return Response({'error': 'Assessment attempt not found'}, status=404)
    if not attempt.assessment.batch_id or not BatchEnrollment.objects.filter(
        batch_id=attempt.assessment.batch_id, student_id=student_id,
    ).exists():
        return Response({'error': 'Student is not enrolled in the assessment batch'}, status=403)
    if request.user.role == 'instructor' and not managed_batches(request.user).filter(pk=attempt.assessment.batch_id).exists():
        return Response({'error': 'Assessment is not in your batch'}, status=403)
    assessment = Assessment.objects.select_for_update().get(pk=attempt.assessment_id)
    if not User.objects.select_for_update().filter(pk=student_id, is_active=True).exists():
        return Response({'error': 'Archived student accounts are read-only. An admin must restore the account first.'}, status=409)
    if assessment.is_archived or assessment.batch.status != 'active':
        return Response({'error': 'Archived assessments are read-only. Restore this assessment before changing retakes.'}, status=409)
    attempt = attempts.select_for_update(of=('self',)).filter(pk=attempt.pk).first()
    if attempt is None:
        return Response({'error': 'The attempt changed. Refresh before updating retake approval.'}, status=409)
    if retake_allowed is not None:
        if attempt.retake_request_status == 'pending':
            return Response({'error': 'Review the pending student request in Retake requests before changing approval.'}, status=409)
        attempt.retake_allowed = retake_allowed
        attempt.save(update_fields=['retake_allowed'])
        record_action(request.user, 'attempt.retake', 'student', student_id, attempt.assessment.batch_id,
                      assessment_id=attempt.assessment_id, retake_allowed=retake_allowed)
    return Response({
        'student_id': student_id,
        'assessment_id': attempt.assessment_id,
        'retake_allowed': attempt.retake_allowed,
        **serialize_attempt_integrity(attempt),
    })


# ── DELETE /api/instructor/students/{id}/ ────────────────────────
@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
@notify_changes('student')
@transaction.atomic
@lifecycle_lock
def instructor_student_remove(request, student_id):
    """Unenroll from a selected owned batch; legacy callers omit batch_id."""
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)
    batch_id, error = _positive_int(request.query_params.get('batch_id'), 'batch_id')
    if error:
        return Response({'error': error, 'field': 'batch_id'}, status=400)
    if request.user.role == 'admin' and batch_id is None:
        return Response({'error': 'Choose the batch to unenroll from.', 'field': 'batch_id'}, status=400)
    batches = managed_batches(request.user)
    if batch_id is not None:
        batches = batches.filter(pk=batch_id)
    # Serialize membership removal with attempt start and cycle closeout.
    list(batches.select_for_update().order_by('id'))
    removed_orders = dict(BatchEnrollment.objects.filter(batch__in=batches, student_id=student_id).values_list('batch_id', 'assessment_order'))
    removed_batches = list(removed_orders)
    deleted, _ = BatchEnrollment.objects.filter(
        batch__in=batches, student_id=student_id
    ).delete()
    if deleted == 0:
        return Response({'error': 'Student not found in your batches'}, status=404)
    Recommendation.objects.filter(student_id=student_id, batch_id__in=removed_batches).update(is_current=False)
    CombinedCompetencyProfile.objects.filter(student_id=student_id, batch_id__in=removed_batches).update(is_finalized=False, finalized_at=None)
    for removed_batch in removed_batches:
        record_action(request.user, 'enrollment.remove', 'student', student_id, removed_batch,
                      assessment_order=removed_orders[removed_batch])
    return Response({'deleted': True, 'student_id': student_id})


# ── GET /api/instructor/batches/{id}/students/ ───────────────────
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def instructor_batch_students(request, batch_id):
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)

    try:
        batch_query = managed_batches(request.user).filter(id=batch_id)
        batch = batch_query.get()
    except Batch.DoesNotExist:
        return Response({'error': 'Batch not found'}, status=404)

    from .collection_queries import batch_collection, detail_student_id
    if 'page' in request.query_params:
        return Response(batch_collection(request.query_params, batch))
    student_id = detail_student_id(request.query_params)
    if student_id is not None and not BatchEnrollment.objects.filter(batch=batch, student_id=student_id).exists():
        return Response({'error': 'Student not found in this batch'}, status=404)
    return Response(_batch_students_payload(batch, [student_id] if student_id is not None else None))


def _batch_students_payload(batch, student_ids=None, *, include_history=True):
    enrollment_query = BatchEnrollment.objects.filter(batch=batch).select_related('student')
    if student_ids is not None:
        enrollment_query = enrollment_query.filter(student_id__in=student_ids)
    enrollments = list(enrollment_query)
    student_objs = [e.student for e in enrollments]
    student_ids  = [s.id for s in student_objs]

    batch_assessments = list(Assessment.objects.filter(batch=batch).order_by('display_order', 'created_at', 'id'))

    # ── Bulk-load responses and scores for all students ──────────────
    response_map = {}   # student_id -> StudentResponse
    scores_map   = {}   # student_id -> { category_name: percentage }

    if batch_assessments:
        for resp in StudentResponse.objects.filter(
            assessment__in=batch_assessments, student_id__in=student_ids
        ).order_by('student_id', '-started_at', '-id'):
            response_map.setdefault(resp.student_id, resp)

        for score in SkillScore.objects.filter(
            assessment__in=batch_assessments, student_id__in=student_ids
        ).select_related('skill_category'):
            scores_map.setdefault(score.student_id, {})
            scores_map[score.student_id][score.skill_category.name] = {
                'percentage': round(score.percentage, 1),
                'tag': get_qualitative_tag(score.percentage)
            }

    profile_map = latest_competency_profiles(student_ids, batch=batch)

    # ── Bulk-load top-3 company recommendations per student ──────────
    from collections import defaultdict
    all_recs = (
        eligible_recommendations(Recommendation.objects.filter(student_id__in=student_ids, batch=batch, is_current=True))
        .select_related('position', 'position__company')
        .order_by(*order_fields('student_id'))
    )
    recs_by_student = defaultdict(list)
    for r in all_recs:
        if len(recs_by_student[r.student_id]) < 3:
            recs_by_student[r.student_id].append(r)

    placements_by_student = _visible_placements_by_student(student_ids, batch=batch)
    combined_states = bulk_management_states(student_objs, batch, include_history=include_history, include_inactive_history=True)
    current_approved_ids = set(allocated_approvals(student_id__in=student_ids).values_list('student_id', flat=True))

    students = []
    for e in enrollments:
        s    = e.student
        resp = response_map.get(s.id)
        combined_state, unlocked = combined_states[s.id]
        if not s.is_active:
            unlocked = False
        students.append({
            'id':             s.id,
            'name':           s.name,
            'email':          s.email,
            'school_id':      s.school_id,
            'course':         s.course,
            'photo_url':      s.photo_url,
            'is_active':      s.is_active,
            'historical_evidence': not s.is_active,
            'has_current_approval': s.id in current_approved_ids,
            'has_submitted': combined_state.get('competency_locked', not unlocked) is False,
            **combined_state,
            'retake_allowed': resp.retake_allowed if resp else False,
            **serialize_attempt_integrity(resp),
            'skill_scores':   scores_map.get(s.id, {}),
            'competency_profile': serialize_competency_profile(profile_map.get(s.id)),
            'enrolled_at':    e.enrolled_at,
            'address':        s.address or {},
            'placement':      _serialize_placement_visibility(
                placements_by_student.get(s.id), include_unplaced=True,
            ),
            'top_recommendations': [
                {**api_fields(r),
                    'position':    r.position.title,
                    'company':     r.position.company.name,
                    **image_fields(r.position.company, 'company_'),
                    'match_score': round(r.match_score, 2),
                    'category_score_component': r.category_score_component,
                    'nlp_score_component': r.nlp_score_component,
                    'location_score_component': r.location_score_component,
                    'model_used': r.model_used,
                    'distance_km': r.distance_km,
                    'lat':         r.position.company.location_lat,
                    'lng':         r.position.company.location_lng,
                }
                for r in recs_by_student.get(s.id, []) if unlocked
            ],
        })

    published = [a for a in batch_assessments if a.publication_status == Assessment.PUBLICATION_PUBLISHED]
    return {
        'batch': {'id': batch.id, 'name': batch.name},
        'summary': {
            'published_required_count': sum(a.is_required and a.include_in_competency for a in published),
            'optional_count': sum(not a.is_required for a in published),
            'student_count': len(students),
            'completed_students': sum(s['all_required_completed'] for s in students),
            'in_progress_students': sum(not s['all_required_completed'] for s in students),
            'stopped_or_flagged_students': sum(any(r['is_flagged'] or r['attempt_status'] == StudentResponse.STATUS_STOPPED for r in s['assessment_results']) for s in students),
            'retake_approved_students': sum(any(r['retake_allowed'] for r in s['assessment_results']) for s in students),
            'recommendations_unlocked_students': sum(not s['recommendations_locked'] for s in students),
        },
        'students': students,
    }


@never_cache
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def management_assessment_reports(request):
    """Scoped assessment reports. JSON powers previews; CSV is a tabular export."""
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)
    report_type = request.query_params.get('type', 'batch_progress')
    if report_type not in ('batch_progress', 'student_competency', 'assessment_completion'):
        return Response({'error': 'Invalid report type'}, status=400)
    batch_id = request.query_params.get('batch_id')
    student_id = request.query_params.get('student_id')
    assessment_id = request.query_params.get('assessment_id')
    institute_id = request.query_params.get('institute_id')
    program_id = request.query_params.get('program_id')
    for value in (batch_id, student_id, assessment_id, institute_id, program_id):
        if value and (len(value) > 18 or not value.isascii() or not value.isdigit() or int(value) < 1):
            return Response({'error': 'Invalid report filter'}, status=400)
    batches = managed_batches(request.user).select_related('instructor')
    if batch_id:
        batches = batches.filter(id=batch_id)
    batches = batches.filter(batch_visibility_q(institute_id, program_id))
    if assessment_id:
        batches = batches.filter(assessment__id=assessment_id)
    batch_ids = list(batches.values_list('id', flat=True))
    if batch_id and not batch_ids:
        return Response({'error': 'Batch not found'}, status=404)
    if (institute_id or program_id) and not batch_ids and request.user.role == 'instructor':
        return Response({'error': 'No accessible batches in this scope.'}, status=404)
    all_assessments = list(Assessment.objects.filter(batch_id__in=batch_ids)
                       .select_related('batch', 'batch__instructor')
                       .prefetch_related('questions__skill_category')
                       .order_by('batch__name', 'display_order', 'created_at', 'id'))
    assessments = all_assessments
    if assessment_id:
        assessments = [a for a in assessments if str(a.id) == str(assessment_id)]
        if not assessments:
            return Response({'error': 'Assessment not found'}, status=404)
    enrollments = list(BatchEnrollment.objects.filter(batch_id__in=batch_ids)
                       .select_related('student', 'batch', 'batch__instructor'))
    if student_id:
        enrollments = [e for e in enrollments if str(e.student_id) == str(student_id)]
        if not enrollments:
            return Response({'error': 'Student not found'}, status=404)
    response_map = {(r.student_id, r.assessment_id): r for r in
                    StudentResponse.objects.filter(assessment__batch_id__in=batch_ids)
                    .select_related('assessment')}
    assessment_by_batch = {}
    for assessment in all_assessments:
        assessment_by_batch.setdefault(assessment.batch_id, []).append(assessment)
    report_states = {}
    for batch_group in batches:
        group_students = [e.student for e in enrollments if e.batch_id == batch_group.id]
        if group_students:
            report_states[batch_group.id] = bulk_management_states(group_students, batch_group)
    student_rows = []
    for enrollment in enrollments:
        assigned = assessment_by_batch.get(enrollment.batch_id, [])
        state, unlocked = report_states[enrollment.batch_id][enrollment.student_id]
        student_rows.append({
            'student_id': enrollment.student_id,
            'school_id': enrollment.student.school_id,
            'student': enrollment.student.name,
            'batch_id': enrollment.batch_id,
            'batch': enrollment.batch.name,
            'instructor': enrollment.batch.instructor.name if enrollment.batch.instructor else '',
            'completed_required_count': state['completed_required_count'],
            'total_required_count': state['total_required_count'],
            'remaining_required_count': state['remaining_required_count'],
            'recommendations_locked': not unlocked,
            'assessments': [{
                'id': a.id, 'title': a.title, 'required': a.is_required,
                'included': a.include_in_competency,
                'status': response_map[(enrollment.student_id, a.id)].status if (enrollment.student_id, a.id) in response_map else 'not_started',
                'flagged': bool((r := response_map.get((enrollment.student_id, a.id))) and r.is_flagged),
                'retake_allowed': bool((r := response_map.get((enrollment.student_id, a.id))) and r.retake_allowed),
            } for a in assigned if a.publication_status == 'published' and (not assessment_id or str(a.id) == str(assessment_id))],
        })
    if report_type == 'assessment_completion':
        rows = []
        assigned_counts = {}
        enrolled_by_batch = {}
        for enrollment in enrollments:
            assigned_counts[enrollment.batch_id] = assigned_counts.get(enrollment.batch_id, 0) + 1
            enrolled_by_batch.setdefault(enrollment.batch_id, set()).add(enrollment.student_id)
        attempts_by_assessment = {}
        for attempt in response_map.values():
            if attempt.student_id in enrolled_by_batch.get(attempt.assessment.batch_id, set()):
                attempts_by_assessment.setdefault(attempt.assessment_id, []).append(attempt)
        for a in assessments:
            attempts = attempts_by_assessment.get(a.id, [])
            submitted = sum(r.status == StudentResponse.STATUS_SUBMITTED and r.submitted_at and not r.is_flagged for r in attempts)
            in_progress = sum(r.status == StudentResponse.STATUS_IN_PROGRESS for r in attempts)
            stopped = sum(r.status == StudentResponse.STATUS_STOPPED or r.is_flagged for r in attempts)
            assigned = assigned_counts.get(a.batch_id, 0)
            rows.append({'assessment_id': a.id, 'assessment': a.title, 'batch': a.batch.name,
                         'instructor': a.batch.instructor.name if a.batch.instructor else '',
                         'publication_status': a.publication_status, 'required': a.is_required,
                         'assigned': assigned, 'submitted': submitted, 'in_progress': in_progress,
                         'not_started': max(assigned - len(attempts), 0), 'stopped_or_flagged': stopped,
                         'completion_percentage': round(submitted * 100 / assigned, 1) if assigned else 0})
    elif report_type == 'student_competency':
        rows = []
        rec_map = {}
        for rec in eligible_recommendations(Recommendation.objects.filter(
                student_id__in=[e.student_id for e in enrollments], batch_id__in=batch_ids, is_current=True)
        ).select_related('position', 'position__company').prefetch_related('position__requirements__skill_category').order_by(*order_fields('student_id')):
            rec_map.setdefault((rec.student_id, rec.batch_id), []).append(rec)
        placements = {(sid, bid): row for bid in batch_ids for sid, row in
                      _visible_placements_by_student([e.student_id for e in enrollments], batch=bid).items()}
        student_rows_by_key = {(row['student_id'], row['batch_id']): row for row in student_rows}
        assessment_titles = {assessment.id: assessment.title for assessment in all_assessments}
        source_ids_by_key = {(profile.student_id, profile.batch_id): profile.included_assessment_ids
                             for profile in CombinedCompetencyProfile.objects.filter(
                                 student_id__in=[e.student_id for e in enrollments], batch_id__in=batch_ids)}
        for enrollment in enrollments:
            state, unlocked = report_states[enrollment.batch_id][enrollment.student_id]
            recs = rec_map.get((enrollment.student_id, enrollment.batch_id), []) if unlocked else []
            profile = state['combined_competency_profile'] if unlocked else None
            source_ids = source_ids_by_key.get((enrollment.student_id, enrollment.batch_id), []) if unlocked else []
            rows.append({**student_rows_by_key[(enrollment.student_id, enrollment.batch_id)],
                         'individual_results': [{key: result[key] for key in (
                             'id', 'title', 'attempt_status', 'submitted_at', 'is_required',
                             'include_in_competency', 'is_flagged', 'category_scores')}
                             for result in state['assessment_results']
                             if not assessment_id or str(result['id']) == str(assessment_id)],
                         'combined_category_scores': state['combined_category_scores'],
                         'combined_competency_profile': profile,
                         'included_assessments': [{'id': source_id, 'title': assessment_titles.get(source_id, 'Assessment unavailable')}
                                                  for source_id in source_ids],
                         'final_recommendations': [{'rank': rank, **serialize_recommendation(rec)} for rank, rec in enumerate(recs, 1)],
                         'placement': _serialize_placement_visibility(placements.get((enrollment.student_id, enrollment.batch_id)), include_unplaced=True)})
    else:
        rows = student_rows
    scope_note = 'Includes institute-shared batches with full rosters; program selection does not split their students.' if batches.filter(program__isnull=True, institute__isnull=False).exists() else ''
    payload = {'report_type': report_type, 'generated_at': timezone.now(), 'scope_note': scope_note,
               'filters': {'batch_id': batch_id, 'student_id': student_id, 'assessment_id': assessment_id,
                           'institute_id': institute_id, 'program_id': program_id},
               'rows': rows}
    if request.query_params.get('export') != 'csv':
        return Response(payload)
    output = HttpResponse(content_type='text/csv; charset=utf-8')
    generated_local = timezone.localtime(timezone.now(), PROJECT_TIMEZONE)
    output['Content-Disposition'] = f'attachment; filename="skillbridge-{report_type}-{generated_local.date()}.csv"'
    output.write('\ufeff')
    writer = SafeCSVWriter(output)
    writer.writerow(['SkillBridge Assessment Report', report_type, generated_local.strftime('%Y-%m-%d %H:%M %Z')])
    writer.writerow(['Filters', f'Batch: {batch_id or "all"}', f'Student: {student_id or "all"}', f'Assessment: {assessment_id or "all"}', f'Institute: {institute_id or "all"}', f'Program: {program_id or "all"}', scope_note])
    if not rows:
        writer.writerow(['No records match the selected filters.'])
    elif report_type == 'assessment_completion':
        fields = ['assessment_id', 'assessment', 'batch', 'instructor', 'publication_status', 'required', 'assigned', 'submitted', 'in_progress', 'not_started', 'stopped_or_flagged', 'completion_percentage']
        writer.writerow(fields)
        for row in rows:
            writer.writerow([row[field] for field in fields])
    elif report_type == 'student_competency':
        writer.writerow(['Student ID', 'Student', 'Batch', 'Instructor', 'Assessment', 'Attempt status',
                         'Individual category scores', 'Combined category scores', 'Included assessments',
                         'Combined competency summary', 'Suggested development focus', 'Individual assessment summary', 'Recommendations', 'Final ranked recommendations',
                         'Placement', 'Completed required', 'Total required'])
        for row in rows:
            combined = '; '.join(f"{score['category']}: {score['raw_score']}/{score['max_score']} ({category_percentage(score['percentage'])})"
                                 for score in row['combined_category_scores'])
            included = '; '.join(assessment['title'] for assessment in row['included_assessments'])
            recommendations = '; '.join(f"#{rec['rank']} {rec['company']} - {rec['position']} ({report_label(rec)})"
                                        for rec in row['final_recommendations'])
            placement = row['placement']
            placement_text = (f"Approved: {placement['company']['name']} - {placement['position']['title']}"
                              if placement['status'] == 'approved' else placement['status'].replace('_', ' ').title())
            for result in row['individual_results'] or [{}]:
                individual = '; '.join(f"{score['category']}: {score['raw_score']}/{score['max_score']} ({category_percentage(score['percentage'])})"
                                       for score in result.get('category_scores', []))
                writer.writerow([row['school_id'], row['student'], row['batch'], row['instructor'],
                                 result.get('title', ''), result.get('attempt_status') or 'not_started',
                                 individual, combined, included,
                                 assessment_summary(row['combined_category_scores'])['summary'] if not row['recommendations_locked'] else '',
                                 development_text(row['combined_category_scores'], locked=row['recommendations_locked']),
                                 assessment_summary(result.get('category_scores', []), scope='individual')['summary'] if result.get('attempt_status') == 'submitted' and not result.get('is_flagged') else '',
                                 'Locked' if row['recommendations_locked'] else 'Unlocked', recommendations,
                                 placement_text, row['completed_required_count'], row['total_required_count']])
    else:
        writer.writerow(['Student ID', 'Student', 'Batch', 'Instructor', 'Assessment', 'Attempt status', 'Required', 'Flagged', 'Completed required', 'Total required', 'Recommendations locked', 'Combined categories', 'Combined competency summary', 'Final recommendation'])
        for row in rows:
            for item in row['assessments'] or [{}]:
                writer.writerow([row['school_id'], row['student'], row['batch'], row['instructor'],
                                 item.get('title', ''), item.get('status', ''), item.get('required', ''),
                                 item.get('flagged', ''), row['completed_required_count'], row['total_required_count'],
                                 row['recommendations_locked'],
                                 ', '.join(f"{score['category']}: {category_percentage(score['percentage'])}" for score in row.get('combined_category_scores', [])),
                                 assessment_summary(row.get('combined_category_scores', []))['summary'] if not row['recommendations_locked'] else '',
                                 ', '.join(f"{rec['company']} — {rec['position']} ({report_label(rec)})" for rec in row.get('final_recommendations', []))])
    return output


# ════════════════════════════════════════════════════════════════════════════
# INSTRUCTOR — Assessments
# ════════════════════════════════════════════════════════════════════════════

# ── GET /api/instructor/assessments/   POST /api/instructor/assessments/ ─
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@notify_changes('assessment')
@transaction.atomic
@lifecycle_lock
def instructor_assessments(request):
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)

    if request.method == 'GET':
        assessments = (Assessment.objects.all()
                       .select_related('batch__instructor', 'batch__institute', 'batch__program',
                                       'created_by', 'archived_by', 'framework__program__institute')
                       .prefetch_related('questions__skill_category')
                       .annotate(
                           submission_total=Count('responses', filter=Q(responses__status=StudentResponse.STATUS_SUBMITTED), distinct=True),
                           completion_total=Count('responses', filter=Q(responses__status=StudentResponse.STATUS_SUBMITTED, responses__submitted_at__isnull=False, responses__is_flagged=False), distinct=True),
                           flagged_total=Count('responses', filter=Q(responses__is_flagged=True) | Q(responses__status=StudentResponse.STATUS_STOPPED), distinct=True),
                           attempt_total=Count('responses', distinct=True),
                           unfinished_total=Count('responses', filter=Q(responses__status=StudentResponse.STATUS_IN_PROGRESS), distinct=True),
                           assigned_total=Count('batch__enrollments', distinct=True),
                       ).order_by('batch__name', 'display_order', 'created_at', 'id'))
        if request.user.role == 'instructor':
            assessments = assessments.filter(Q(pk__in=managed_assessments(request.user))).distinct()

        return Response([{
            'id':               a.id,
            **archive_metadata(a),
            **authoring_metadata(a),
            'title':            a.title,
            'batch_id':         a.batch_id,
            'batch_name':       a.batch.name if a.batch else None,
            'institute_id': a.framework.program.institute_id if a.framework else (a.batch.institute_id if a.batch else None),
            'institute_code': (a.framework.program.institute.code if a.framework else
                               (a.batch.institute.code if a.batch and a.batch.institute else None)),
            'program_code': (a.framework.program.code if a.framework else
                             (a.batch.program.code if a.batch and a.batch.program else None)),
            'instructor_id': a.batch.instructor_id if a.batch else None,
            'created_by_id': a.created_by_id,
            'created_by_name': a.created_by.name,
            'instructor_name':  a.batch.instructor.name if a.batch and a.batch.instructor else a.created_by.name,
            'duration_minutes': a.duration_minutes,
            'is_active':        a.is_active,
            'publication_status': a.publication_status,
            'is_required': a.is_required,
            'include_in_competency': a.include_in_competency,
            'display_order': a.display_order,
            'available_at': a.available_at,
            'due_at': a.due_at,
            'question_count':   len(a.questions.all()),
            'categories': sorted({q.skill_category.name for q in a.questions.all() if q.skill_category}),
            'submission_count': a.submission_total,
            'completion_count': a.completion_total,
            'attempt_count': a.attempt_total,
            'unfinished_attempt_count': a.unfinished_total,
            'flagged_count': a.flagged_total,
            'assigned_count': a.assigned_total,
            'completion_rate': round(100 * a.completion_total / a.assigned_total, 1) if a.assigned_total else 0,
            'questions_locked': a.attempt_total > 0,
            'availability_status': assessment_availability(a),
            'created_at':       a.created_at,
        } for a in assessments])

    # ── POST: Create assessment with nested questions ─────────────────────
    data = request.data

    title            = data.get('title', '').strip()
    batch_id         = data.get('batch_id')
    try:
        duration_minutes = int(data.get('duration_minutes', 60))
    except (TypeError, ValueError):
        return Response({'error': 'Duration must be a positive number.', 'field': 'duration_minutes'}, status=400)
    questions_data   = data.get('questions', [])
    try:
        is_required = parse_boolean(data.get('is_required', True), 'is_required')
        include_in_competency = parse_boolean(data.get('include_in_competency', True), 'include_in_competency')
        legacy_active = parse_boolean(data['is_active'], 'is_active') if 'is_active' in data else None
        if legacy_active is not None:
            if 'publication_status' in data and (data['publication_status'] == 'published') != legacy_active:
                raise ValueError('is_active conflicts with publication_status.')
        if not isinstance(questions_data, list):
            raise ValueError('questions must be a list.')
        normalized_questions = []
        for index, question in enumerate(questions_data):
            if not isinstance(question, dict):
                raise ValueError(f'questions.{index} must be a question object.')
            normalized_questions.append(parse_question_fields(question))
        questions_data = normalized_questions
    except ValueError as exc:
        return Response({'error': str(exc)}, status=400)

    if not title:
        return Response({'error': 'title is required'}, status=400)
    if duration_minutes < 1:
        return Response({'error': 'Duration must be a positive number.', 'field': 'duration_minutes'}, status=400)

    # Validate batch belongs to this instructor
    batch = None
    if batch_id:
        try:
            batch_query = managed_batches(request.user)
            batch = batch_query.get(id=batch_id)
        except Batch.DoesNotExist:
            return Response({'error': 'Batch not found or not yours'}, status=404)

    # Old clients omit publication_status and still publish; the new creator sends draft explicitly.
    from functools import cache
    from .authoring_scope import UNSET, resolve_framework, category_fields, bind_batch
    framework = resolve_framework(request.user, batch, data.get('framework_id', UNSET), creating=True)
    if framework:
        from .competencies import framework_payload, expect_digest
        expect_digest(data.get('framework_digest'), framework_payload(framework, request.user)['digest'])
    category_cache = {category.id: category for category in framework.categories.all()} if framework else None
    legacy_name = cache(_question_category_name)
    questions_data = [category_fields(question, framework, legacy_name, category_cache=category_cache)
                      for question in questions_data]
    from .question_bank import check_copies, lineage, audit_copies
    check_copies(request.user, framework, questions_data)
    publication_status = data.get('publication_status', 'closed' if legacy_active is False else 'published')
    if publication_status not in dict(Assessment.PUBLICATION_CHOICES):
        return Response({'error': 'Invalid publication_status'}, status=400)
    try:
        display_order = int(data.get('display_order', 0))
        available_at = _parse_assessment_datetime(data.get('available_at'))
        due_at = _parse_assessment_datetime(data.get('due_at'))
    except (TypeError, ValueError):
        return Response({'error': 'Invalid assessment metadata'}, status=400)
    if display_order < 0 or (available_at and due_at and due_at <= available_at):
        return Response({'error': 'Invalid assessment dates or display order'}, status=400)
    if publication_status == Assessment.PUBLICATION_PUBLISHED:
        if batch is None:
            return Response({'error': 'Choose a batch before publishing.', 'field': 'batch_id'}, status=400)
        if not questions_data:
            return Response({'error': 'Add at least one question before publishing.', 'field': 'questions'}, status=400)
        from .assessment_authoring import missing_category_error
        if error := missing_category_error(question['category'] for question in questions_data):
            return Response({'error': error, 'field': 'questions'}, status=400)
        for index, question in enumerate(questions_data):
            error = _question_error(question)
            if error:
                return Response({'error': error, 'field': f'questions.{index}'}, status=400)
    elif not questions_data:
        questions_data = []

    bind_batch(batch, framework)
    from .assessment_templates import capture, source_version
    # Create the assessment
    assessment = Assessment.objects.create(
        bank_version=source_version(request.user, data, framework),
        title=title,
        created_by=request.user,
        batch=batch,
        framework=framework,
        duration_minutes=duration_minutes,
        publication_status=publication_status,
        is_required=is_required,
        include_in_competency=include_in_competency,
        display_order=display_order,
        available_at=available_at,
        due_at=due_at,
    )

    pending_questions = []
    legacy_categories = {}
    for order, q_data in enumerate(questions_data, start=1):
        q_text    = q_data.get('question_text', '').strip()
        q_type    = q_data.get('question_type', 'mcq').lower()
        cat_name  = q_data.get('category', '').strip()
        if not q_text:
            continue
        if q_type not in ('mcq', 'truefalse', 'identification'):
            q_type = 'mcq'

        # Auto-create category if needed
        cat = None
        if framework:
            cat = q_data.get('_category')
        elif cat_name:
            if cat_name not in legacy_categories:
                cat, cat_created = SkillCategory.objects.filter(framework__isnull=True).get_or_create(
                    name__iexact=cat_name,
                    defaults={'name': cat_name, 'created_by': request.user}
                )
                category_created(cat_created)
                legacy_categories[cat_name] = cat
            cat = legacy_categories[cat_name]

        question = Question(
            assessment=assessment,
            skill_category=cat,
            source_category=q_data.get('source_category'),
            **lineage(q_data),
            question_text=q_text,
            question_type=q_type,
            question_order=order,
        )
        pending_questions.append((question, q_data))

    created_questions = Question.objects.bulk_create([question for question, _ in pending_questions])
    answer_choices = []
    for question, q_data in pending_questions:
        choices = q_data.get('choices', [])
        correct_answer = q_data.get('correct_answer', '')

        # Create choices
        if question.question_type == 'identification':
            # Store correct answer as a single AnswerChoice with is_correct=True
            if correct_answer:
                answer_choices.append(AnswerChoice(
                    question=question,
                    choice_text=correct_answer.strip(),
                    is_correct=True,
                ))
        else:
            for c in choices:
                answer_choices.append(AnswerChoice(
                    question=question,
                    choice_text=c.get('text', '').strip(),
                    is_correct=c['is_correct'],
                ))
    AnswerChoice.objects.bulk_create(answer_choices)

    audit_copies(request.user, assessment, questions_data)
    capture(request.user, assessment)
    record_action(request.user, 'assessment.create', 'assessment', assessment.id, assessment.batch_id,
                  after=assessment_state(assessment), question_count=len(created_questions))

    if batch and assessment.publication_status == Assessment.PUBLICATION_PUBLISHED and assessment.is_required and assessment.include_in_competency:
        recalculate_enrolled_students(batch)

    return Response({
        'id':               assessment.id,
        'title':            assessment.title,
        'batch_id':         assessment.batch_id,
        'duration_minutes': assessment.duration_minutes,
        'question_count':   len(created_questions),
        'publication_status': assessment.publication_status,
    }, status=201)


# ── PATCH /api/instructor/assessments/{id}/ ──────────────────────
@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
@notify_changes('assessment')
@transaction.atomic
@lifecycle_lock
def instructor_assessment_detail(request, assessment_id):
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)

    try:
        queryset = managed_assessments(request.user)
        assessment = queryset.select_for_update(of=('self',)).get(id=assessment_id)
    except Assessment.DoesNotExist:
        return Response({'error': 'Assessment not found'}, status=404)

    if assessment.is_archived:
        return Response({'error': 'Archived assessments are read-only. Restore this assessment before editing.'}, status=409)

    old_scoring_state = (
        assessment.publication_status, assessment.is_required, assessment.include_in_competency,
    )
    before = assessment_state(assessment)
    timing_before = {field: getattr(assessment, field) for field in ('duration_minutes', 'available_at', 'due_at', 'publication_status')}
    if 'batch_id' in request.data and request.data['batch_id'] is not None and (type(request.data['batch_id']) is not int or request.data['batch_id'] <= 0):
        return Response({'error': 'Choose a valid batch.', 'field': 'batch_id'}, status=400)
    if 'batch_id' in request.data and request.data['batch_id'] != assessment.batch_id:
        if assessment.batch_id is not None or assessment.publication_status != Assessment.PUBLICATION_DRAFT or StudentResponse.objects.filter(assessment=assessment).exists():
            return Response({'error': 'Only a batchless draft without attempts can be assigned.', 'field': 'batch_id'}, status=409)
        batch_id = request.data['batch_id']
        if type(batch_id) is not int or batch_id <= 0:
            return Response({'error': 'Choose a valid batch.', 'field': 'batch_id'}, status=400)
        batch = managed_batches(request.user).filter(pk=batch_id, status='active').first()
        if batch is None:
            return Response({'error': 'Active batch not found.', 'field': 'batch_id'}, status=404)
        assessment.batch = batch

    from .authoring_scope import UNSET, resolve_framework, bind_batch
    framework = resolve_framework(request.user, assessment.batch, request.data.get('framework_id', UNSET), existing=assessment,
                                  creating=before['batch_id'] is None and assessment.batch_id is not None)

    # Only allow changing non-question fields after students may have submitted
    if 'title' in request.data:
        if not isinstance(request.data['title'], str) or len(request.data['title'].strip()) > 255:
            return Response({'error': 'Title must be text with at most 255 characters.', 'field': 'title'}, status=400)
        assessment.title = request.data['title'].strip()
    if 'duration_minutes' in request.data:
        try:
            assessment.duration_minutes = int(request.data['duration_minutes'])
        except (TypeError, ValueError):
            return Response({'error': 'Invalid duration_minutes', 'field': 'duration_minutes'}, status=400)
        if assessment.duration_minutes < 1:
            return Response({'error': 'Invalid duration_minutes', 'field': 'duration_minutes'}, status=400)
    if 'is_active' in request.data:
        try:
            is_active = parse_boolean(request.data['is_active'], 'is_active')
        except ValueError as exc:
            return Response({'error': str(exc), 'field': 'is_active'}, status=400)
        if 'publication_status' in request.data and (request.data['publication_status'] == 'published') != is_active:
            return Response({'error': 'is_active conflicts with publication_status.', 'field': 'is_active'}, status=400)
        assessment.publication_status = 'published' if is_active else 'closed'

    if 'publication_status' in request.data:
        if request.data['publication_status'] not in dict(Assessment.PUBLICATION_CHOICES):
            return Response({'error': 'Invalid publication_status'}, status=400)
        assessment.publication_status = request.data['publication_status']
    for field in ('is_required', 'include_in_competency'):
        if field in request.data:
            try:
                setattr(assessment, field, parse_boolean(request.data[field], field))
            except ValueError as exc:
                return Response({'error': str(exc), 'field': field}, status=400)
    if 'display_order' in request.data:
        try:
            assessment.display_order = int(request.data['display_order'])
        except (TypeError, ValueError):
            return Response({'error': 'Invalid display_order'}, status=400)
        if assessment.display_order < 0:
            return Response({'error': 'Invalid display_order'}, status=400)
    for field in ('available_at', 'due_at'):
        if field in request.data:
            try:
                parsed = _parse_assessment_datetime(request.data[field])
            except (TypeError, ValueError):
                return Response({'error': f'Invalid {field}'}, status=400)
            setattr(assessment, field, parsed)
    if assessment.available_at and assessment.due_at and assessment.due_at <= assessment.available_at:
        return Response({'error': 'due_at must follow available_at'}, status=400)
    if not assessment.title:
        return Response({'error': 'Title is required.', 'field': 'title'}, status=400)
    from .assessment_policy import validate_settings_change
    validate_settings_change(assessment, timing_before)
    question_plan = None
    if 'question_changes' in request.data:
        from .assessment_authoring import prepare_changes
        question_plan = prepare_changes(assessment, request.data['question_changes'], _question_category_name, _question_error)
    if assessment.publication_status == Assessment.PUBLICATION_PUBLISHED:
        if assessment.batch_id is None:
            return Response({'error': 'Choose a batch before publishing.', 'field': 'batch_id'}, status=400)
        error = _stored_question_error(assessment) if question_plan is None else None
        if error:
            return Response({'error': error, 'field': 'questions'}, status=400)
    if (assessment.publication_status == Assessment.PUBLICATION_DRAFT and
            old_scoring_state[0] != Assessment.PUBLICATION_DRAFT and
            StudentResponse.objects.filter(assessment=assessment).exists()):
        return Response({'error': 'An assessment with attempts cannot return to draft.'}, status=409)

    if question_plan is not None:
        from .assessment_authoring import apply_changes
        apply_changes(assessment, question_plan, request.user)
    bind_batch(assessment.batch, framework)
    assessment.save()
    if before['publication_status'] != 'published' or assessment.bank_version_id:
        from .assessment_templates import capture
        capture(request.user, assessment)
    record_action(request.user, 'assessment.update', 'assessment', assessment.id, assessment.batch_id,
                  before=before, after=assessment_state(assessment),
                  question_change_counts={key: len(value) for key, value in request.data.get('question_changes', {}).items()},
                  title_changed='title' in request.data, schedule_changed=any(key in request.data for key in ('available_at', 'due_at')))
    new_scoring_state = (
        assessment.publication_status, assessment.is_required, assessment.include_in_competency,
    )
    if assessment.batch_id and old_scoring_state != new_scoring_state:
        recalculate_enrolled_students(assessment.batch)

    from .assessment_authoring import authoring_questions
    return Response({
        'id':               assessment.id,
        'title':            assessment.title,
        'duration_minutes': assessment.duration_minutes,
        'is_active':        assessment.is_active,
        'publication_status': assessment.publication_status,
        'is_required': assessment.is_required,
        'include_in_competency': assessment.include_in_competency,
        'display_order': assessment.display_order,
        'available_at': assessment.available_at,
        'due_at': assessment.due_at,
        'batch_id': assessment.batch_id,
        'batch_name': assessment.batch.name if assessment.batch else None,
        **authoring_metadata(assessment),
        **({'questions': authoring_questions(assessment)} if question_plan is not None else {}),
    })


# ── GET /api/instructor/assessments/{id}/questions/ ──────────────
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def instructor_assessment_questions(request, assessment_id):
    """Return full question list for instructor review/edit."""
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)

    try:
        queryset = managed_assessments(request.user)
        assessment = queryset.get(id=assessment_id)
    except Assessment.DoesNotExist:
        return Response({'error': 'Assessment not found'}, status=404)

    questions = assessment.questions.prefetch_related('choices', 'skill_category').order_by('question_order')
    data = []
    for q in questions:
        choices = [
            {'id': c.id, 'text': c.choice_text, 'is_correct': c.is_correct}
            for c in q.choices.all()
        ]
        data.append({
            'id':            q.id,
            'question_text': q.question_text,
            'question_type': q.question_type,
            'question_order': q.question_order,
            **({'source_category': q.source_category} if q.source_category is not None else {}),
            'category':      {'id': q.skill_category.id, 'name': q.skill_category.name} if q.skill_category else None,
            'choices':       choices,
        })

    return Response({
        'assessment': {
            'id':               assessment.id,
            'title':            assessment.title,
            'duration_minutes': assessment.duration_minutes,
            'is_active':        assessment.is_active,
            **authoring_metadata(assessment),
        },
        'questions': data,
    })


# ── POST /api/instructor/assessments/{id}/questions/add/ ──────────────────────
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('question')
@transaction.atomic
@lifecycle_lock
def instructor_assessment_add_questions(request, assessment_id):
    """
    Append new questions (from a parsed file upload) to an existing assessment.
    Once an attempt exists, edits are blocked to preserve submissions and scores.

    Body:
    {
      "questions": [
        {
          "question_text": "What does HTML stand for?",
          "question_type": "mcq",
          "category":      "Web Development",
          "choices":       [
            { "text": "HyperText Markup Language", "is_correct": true  },
            { "text": "High Text Machine Language", "is_correct": false }
          ]
        },
        {
          "question_text": "What does CPU stand for?",
          "question_type": "identification",
          "category":      "Computer Hardware",
          "correct_answer": "Central Processing Unit"
        }
      ],
      "clear_submissions": true    // accepted for old clients; no records are cleared
    }

    Returns:
    {
      "added":                5,
      "total":                30,
      "submissions_cleared":  true
    }
    """
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)

    try:
        queryset = managed_assessments(request.user)
        assessment = queryset.select_for_update(of=('self',)).get(id=assessment_id)
    except Assessment.DoesNotExist:
        return Response({'error': 'Assessment not found'}, status=404)

    if assessment.is_archived:
        return Response({'error': 'Archived assessments are read-only. Restore this assessment before editing.'}, status=409)

    questions_data    = request.data.get('questions', [])
    try:
        if not isinstance(questions_data, list):
            raise ValueError('questions must be a list.')
        questions_data = [parse_question_fields(question) for question in questions_data]
    except (ValueError, AttributeError, TypeError) as exc:
        return Response({'error': str(exc) if isinstance(exc, ValueError) else 'Each question must be an object.'}, status=400)

    if not questions_data:
        return Response({'error': 'at least one question is required'}, status=400)
    from .authoring_scope import resolve_framework, category_fields
    framework = resolve_framework(request.user, assessment.batch, existing=assessment)
    for question in questions_data:
        category_fields(question, framework, _question_category_name)
        if assessment.publication_status == Assessment.PUBLICATION_PUBLISHED:
            error = _question_error(question)
            if error:
                return Response({'error': error, 'field': 'questions'}, status=400)
    if StudentResponse.objects.filter(assessment=assessment).exists():
        return Response({'error': 'Questions cannot be added after an attempt exists; existing submissions are preserved.'}, status=409)

    from .question_bank import check_copies, lineage, audit_copies
    check_copies(request.user, framework, questions_data)
    audit_copies(request.user, assessment, questions_data)
    # Append after the last existing question
    from django.db.models import Max
    current_max = (
        assessment.questions.aggregate(max_order=Max('question_order'))['max_order'] or 0
    )

    created_count = 0
    for i, q_data in enumerate(questions_data, start=1):
        q_text         = q_data.get('question_text', '').strip()
        q_type         = q_data.get('question_type', 'mcq').lower()
        cat_name       = q_data.get('category', '').strip()
        choices        = q_data.get('choices', [])
        correct_answer = q_data.get('correct_answer', '')

        if not q_text:
            continue
        if q_type not in ('mcq', 'truefalse', 'identification'):
            q_type = 'mcq'

        # Auto-create category if needed (same pattern as assessment creation)
        cat = None
        if framework:
            cat = q_data.get('_category')
        elif cat_name:
            cat, cat_created = SkillCategory.objects.filter(framework__isnull=True).get_or_create(
                name__iexact=cat_name,
                defaults={'name': cat_name, 'created_by': request.user}
            )
            category_created(cat_created)

        question = Question.objects.create(
            assessment=assessment,
            skill_category=cat,
            source_category=q_data.get('source_category'),
            **lineage(q_data),
            question_text=q_text,
            question_type=q_type,
            question_order=current_max + i,
        )

        if q_type == 'identification':
            if correct_answer:
                AnswerChoice.objects.create(
                    question=question,
                    choice_text=correct_answer.strip(),
                    is_correct=True,
                )
        else:
            for c in choices:
                text = c.get('text', '').strip()
                if text:
                    AnswerChoice.objects.create(
                        question=question,
                        choice_text=text,
                        is_correct=c['is_correct'],
                    )

        created_count += 1

    submissions_cleared = False

    total = assessment.questions.count()
    if assessment.bank_version_id:
        from .assessment_templates import capture
        capture(request.user, assessment)
    record_action(request.user, 'question.append', 'assessment', assessment.id, assessment.batch_id,
                  added_count=created_count)
    return Response({
        'added':               created_count,
        'total':               total,
        'submissions_cleared': submissions_cleared,
    }, status=201)

# ── PATCH / DELETE  /api/instructor/questions/{id}/ ──────────────────────────
@api_view(['PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
@notify_changes('question')
@transaction.atomic
@lifecycle_lock
def instructor_question_detail(request, question_id):
    """
    PATCH  → update question text, type, choices, category.
    DELETE → permanently remove the question.

    PATCH body (all fields optional — only provided fields are updated):
    {
      "question_text":  "Updated question?",
      "question_type":  "mcq",               // mcq | truefalse | identification
      "category":       "Database",           // auto-created if new; "" to clear
      "choices": [                            // for mcq / truefalse
        { "text": "Option A", "is_correct": true  },
        { "text": "Option B", "is_correct": false }
      ],
      "correct_answer": "Central Processing Unit"  // identification only
    }

    When 'choices' OR 'correct_answer' is present all existing choices are
    replaced atomically.
    """
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)

    # Admins can edit any question; instructors only questions in their own assessments
    try:
        if request.user.role == 'admin':
            question = Question.objects.select_related(
                'assessment', 'skill_category'
            ).prefetch_related('choices').get(id=question_id)
        else:
            question = Question.objects.select_related(
                'assessment', 'skill_category'
            ).prefetch_related('choices').filter(
                Q(assessment__in=managed_assessments(request.user))
            ).get(id=question_id)
    except Question.DoesNotExist:
        return Response({'error': 'Question not found'}, status=404)

    locked_assessment = Assessment.objects.select_for_update().get(pk=question.assessment_id)
    if locked_assessment.is_archived:
        return Response({'error': 'Archived assessments are read-only. Restore this assessment before editing.'}, status=409)
    question.refresh_from_db()
    if StudentResponse.objects.filter(assessment=question.assessment).exists():
        return Response({'error': 'Question changes are locked after an attempt exists.'}, status=409)
    from .authoring_scope import resolve_framework, category_fields
    framework = resolve_framework(request.user, locked_assessment.batch, existing=locked_assessment)

    # ── DELETE ────────────────────────────────────────────────────────────────
    if request.method == 'DELETE':
        record_action(request.user, 'question.delete', 'question', question.id, question.assessment.batch_id,
                      assessment_id=question.assessment_id)
        question.delete()
        if locked_assessment.bank_version_id:
            from .assessment_templates import capture
            capture(request.user, locked_assessment)
        return Response({'ok': True})

    # ── PATCH ─────────────────────────────────────────────────────────────────
    try:
        data = parse_question_fields(request.data, partial=True)
    except ValueError as exc:
        return Response({'error': str(exc), 'field': 'question'}, status=400)
    if 'category' in data or 'category_id' in data:
        category_fields(data, framework, _question_category_name)
    try:
        parsed_choices = parse_choice_flags(data['choices']) if 'choices' in data else None
    except ValueError as exc:
        return Response({'error': str(exc), 'field': 'choices'}, status=400)

    if question.assessment.publication_status == Assessment.PUBLICATION_PUBLISHED:
        existing_choices = [{'text': choice.choice_text, 'is_correct': choice.is_correct} for choice in question.choices.all()]
        candidate = {
            'question_text': question.question_text, 'question_type': question.question_type,
            'category': question.skill_category.name if question.skill_category else '',
            'choices': existing_choices,
            'correct_answer': next((choice['text'] for choice in existing_choices if choice['is_correct']), ''),
            **data,
        }
        error = _question_error(candidate)
        if error:
            return Response({'error': error, 'field': 'question'}, status=400)

    if 'question_text' in data:
        question.question_text = (data['question_text'] or '').strip()

    if 'question_type' in data:
        new_type = (data['question_type'] or '').lower()
        if new_type in ('mcq', 'truefalse', 'identification'):
            question.question_type = new_type

    if framework and ('category' in data or 'category_id' in data):
        question.skill_category = data.get('_category')
    elif 'category' in data:
        cat_name = (data['category'] or '').strip()
        if cat_name:
            cat, cat_created = SkillCategory.objects.filter(framework__isnull=True).get_or_create(
                name__iexact=cat_name,
                defaults={'name': cat_name, 'created_by': request.user}
            )
            category_created(cat_created)
            question.skill_category = cat
        else:
            question.skill_category = None

    question.save()

    # Replace choices only when caller explicitly sends choice data
    if 'choices' in data or 'correct_answer' in data:
        question.choices.all().delete()

        if question.question_type == 'identification':
            correct_answer = (data.get('correct_answer') or '').strip()
            if correct_answer:
                AnswerChoice.objects.create(
                    question=question,
                    choice_text=correct_answer,
                    is_correct=True,
                )
        else:
            for c in (parsed_choices or []):
                text = (c.get('text') or '').strip()
                if text:
                    AnswerChoice.objects.create(
                        question=question,
                        choice_text=text,
                        is_correct=c['is_correct'],
                    )

    if locked_assessment.bank_version_id:
        from .assessment_templates import capture
        capture(request.user, locked_assessment)
    # Return refreshed question so the frontend can reconcile its local state
    record_action(request.user, 'question.update', 'question', question.id, question.assessment.batch_id,
                  assessment_id=question.assessment_id, changed_fields=sorted(data))
    choices_out = [
        {'id': c.id, 'text': c.choice_text, 'is_correct': c.is_correct}
        for c in question.choices.order_by('id').all()
    ]
    return Response({
        'id':             question.id,
        'question_text':  question.question_text,
        'question_type':  question.question_type,
        'question_order': question.question_order,
        'category': (
            {'id': question.skill_category.id, 'name': question.skill_category.name}
            if question.skill_category else None
        ),
        'choices': choices_out,
    })

# ════════════════════════════════════════════════════════════════════════════
# STUDENT — Assessment Flow
# ════════════════════════════════════════════════════════════════════════════

def _student_assessment(request, assessment_id, *, require_available=True, allow_overdue=False):
    """Check role and enrollment; active attempts also require availability."""
    if request.user.role != 'student':
        return None, Response({'error': 'Students only'}, status=403)
    try:
        assessment_id = int(assessment_id)
    except (TypeError, ValueError):
        return None, Response({'error': 'Assessment not found'}, status=404)
    assessment = Assessment.objects.select_related('batch').filter(id=assessment_id).first()
    if assessment is None:
        return None, Response({'error': 'Assessment not found'}, status=404)
    if not assessment.batch_id or not BatchEnrollment.objects.filter(
        batch_id=assessment.batch_id, student=request.user,
    ).exists():
        return None, Response({'error': 'Assessment not found'}, status=404)
    if assessment.publication_status == Assessment.PUBLICATION_DRAFT and not require_available:
        return None, Response({'error': 'Assessment not found'}, status=404)
    if require_available and BatchEnrollment.objects.filter(student=request.user, batch_id=assessment.batch_id,
                                                           profile_review_required=True).exists():
        return None, Response({'error': 'Review and confirm your profile for this batch before continuing.',
                               'code': 'profile_review_required'}, status=409)
    availability = assessment_availability(assessment)
    if require_available and availability != 'available' and not (allow_overdue and availability == 'overdue'):
        return None, Response({'error': 'Assessment unavailable', 'availability_status': availability}, status=409)
    return assessment, None


@api_view(['GET'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def assessment_list(request):
    """Student's current batch assessments, attempts and required progress."""
    if request.user.role != 'student':
        return Response({'error': 'Students only'}, status=403)
    enrollment = current_enrollment(request.user)
    if enrollment is None:
        return Response({'error': 'not_enrolled'}, status=404)
    numbers = assessment_numbers(request.user, enrollment.batch)
    assessments = list(Assessment.objects.filter(
        batch=enrollment.batch,
        publication_status__in=[Assessment.PUBLICATION_PUBLISHED, Assessment.PUBLICATION_CLOSED],
    )
                       .prefetch_related('questions__skill_category')
                       .order_by('display_order', 'created_at', 'id'))
    responses = {r.assessment_id: r for r in StudentResponse.objects.filter(
        student=request.user, assessment__in=assessments,
    ).select_related('assessment__batch')}
    items = []
    for assessment in sorted(assessments, key=lambda item: numbers.get(item.id, float('inf'))):
        response = responses.get(assessment.id)
        if assessment.publication_status == Assessment.PUBLICATION_CLOSED and not (
            response and response.submitted_at and response.status in (
                StudentResponse.STATUS_SUBMITTED, StudentResponse.STATUS_STOPPED,
            )
        ):
            continue
        items.append({
            'id': assessment.id,
            'title': assessment_title(numbers, assessment.id),
            'duration_minutes': assessment.duration_minutes,
            'question_count': len(assessment.questions.all()),
            'categories': [],
            'is_required': assessment.is_required,
            'include_in_competency': assessment.include_in_competency,
            'publication_status': assessment.publication_status,
            'availability_status': assessment_availability(assessment),
            'display_order': numbers.get(assessment.id),
            'available_at': assessment.available_at,
            'due_at': assessment.due_at,
            'attempt_status': response.status if response else None,
            'stopped_reason': response.stopped_reason if response else '',
            'stopped_reason_display': response.stopped_reason_display if response else '',
            'started_at': response.started_at if response else None,
            'submitted_at': response.submitted_at if response else None,
            'retake_allowed': response.retake_allowed if response else False,
            'retake_request': retake_summary(response) if response else {},
            'can_request_retake': bool(response and request_eligible(response)),
            'is_flagged': response.is_flagged if response else False,
            'action': attempt_action(assessment, response),
        })
    return Response({'batch': {'id': enrollment.batch_id, 'name': enrollment.batch.name},
                     'assessments': items, **required_progress(request.user, enrollment.batch)})


# ── GET /api/assessments/active/ ─────────────────────────────────
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def assessment_active(request):
    """
    Temporary compatibility API for the current single-assessment frontend.
    Selects the first incomplete required assessment in this student's saved order.
    """
    user = request.user
    if user.role != 'student':
        return Response({'error': 'Students only'}, status=403)

    enrollment = current_enrollment(user)
    if not enrollment:
        return Response({'error': 'not_enrolled'}, status=404)

    numbers = assessment_numbers(user, enrollment.batch)
    candidates = Assessment.objects.filter(
        batch=enrollment.batch, publication_status='published', is_required=True,
    ).order_by('display_order', 'created_at', 'id')
    assessment = None
    existing = None
    for candidate in sorted(candidates, key=lambda item: numbers.get(item.id, float('inf'))):
        if assessment_availability(candidate) != 'available':
            continue
        attempt = StudentResponse.objects.filter(student=user, assessment=candidate).first()
        if attempt and attempt.status == StudentResponse.STATUS_SUBMITTED and not attempt.retake_allowed:
            continue
        assessment, existing = candidate, attempt
        break
    if assessment is None:
        progress = required_progress(user, enrollment.batch)
        if progress['all_required_completed']:
            return Response({'completed': True, 'state': 'completed', **progress})
        return Response({'error': 'no_available_assessment', 'state': 'unavailable',
                         **progress}, status=409)

    if existing and existing.status == StudentResponse.STATUS_STOPPED and not existing.retake_allowed:
        return Response({
            'id': assessment.id,
            'title': assessment_title(numbers, assessment.id),
            'duration_minutes': assessment.duration_minutes,
            'batch_name': enrollment.batch.name,
            **serialize_attempt_integrity(existing),
        })
    return Response({
        'id':               assessment.id,
        'title':            assessment_title(numbers, assessment.id),
        'duration_minutes': assessment.duration_minutes,
        'batch_name':       enrollment.batch.name,
        **serialize_attempt_integrity(existing),
    })


# ── POST /api/assessments/{id}/start/ ────────────────────────────
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('attempt')
@transaction.atomic
def assessment_start(request, assessment_id):
    """
    Called when the student loads the first question.
    Records started_at for timer anti-cheat.
    Returns full shuffled question list (without revealing correct answers).
    """
    user = request.user
    enrollment = current_enrollment(user)
    if enrollment and enrollment.profile_review_required:
        return Response({'error': 'Review and confirm your profile for your new batch before starting an assessment.',
                         'code': 'profile_review_required'}, status=409)
    assessment, access_error = _student_assessment(request, assessment_id)
    if access_error is not None:
        return access_error

    Batch.objects.select_for_update().get(pk=assessment.batch_id)
    numbers = assessment_numbers(user, assessment.batch)
    # Lock the response while its layout is first created. This prevents two
    # near-simultaneous /start/ requests from returning different arrangements.
    was_retake = False
    with transaction.atomic():
        # Authoring and first delivery serialize on the same parent row, before
        # an attempt exists. Authoring cannot race a delivered grading key.
        locked = Assessment.objects.select_for_update().filter(pk=assessment_id).first()
        if locked is None:
            return Response({'error': 'Assessment not found'}, status=404)
        assessment, access_error = _student_assessment(request, assessment_id)
        if access_error is not None:
            return access_error
        now = timezone.now()
        if assessment.due_at and now >= assessment.due_at:
            return Response({'error': 'The assessment deadline has been reached.'}, status=409)
        response_obj, created = (
            StudentResponse.objects.select_for_update().get_or_create(
                student=user,
                assessment=assessment,
                defaults={'started_at': now},
            )
        )

        if created:
            response_obj.question_layout = build_question_layout(assessment)
            response_obj.status = StudentResponse.STATUS_IN_PROGRESS
            response_obj.save(update_fields=['question_layout', 'status'])
        elif response_obj.submitted_at is not None:
            if not response_obj.retake_allowed:
                return Response({'error': 'Assessment already submitted'}, status=409)

            # The existing model keeps one response row per student/assessment.
            # Snapshot its finalized evidence before starting the next attempt.
            AssessmentAttemptHistory.objects.create(
                response=response_obj,
                interruption_events=response_obj.interruption_events,
                retake_request=request_snapshot(response_obj),
                attempt_number=response_obj.prior_attempts.count() + 1,
                status=response_obj.status,
                started_at=response_obj.started_at,
                duration_seconds=response_obj.duration_seconds,
                expires_at=response_obj.expires_at,
                due_at_snapshot=response_obj.due_at_snapshot,
                extra_time_seconds=response_obj.extra_time_seconds,
                submitted_at=response_obj.submitted_at,
                stopped_at=response_obj.stopped_at,
                stopped_reason=response_obj.stopped_reason,
                is_flagged=response_obj.is_flagged,
                violation_count=response_obj.violation_count,
                violation_events=response_obj.violation_events,
                question_layout=response_obj.question_layout,
                answers=[{
                    'question_id': answer.question_id,
                    'selected_choice_id': answer.selected_choice_id,
                    'text_answer': answer.text_answer,
                } for answer in response_obj.answers.order_by('id')],
                category_scores=[{
                    'category_id': score.skill_category_id,
                    'raw_score': score.raw_score,
                    'max_score': score.max_score,
                    'percentage': score.percentage,
                } for score in SkillScore.objects.filter(
                    student=user, assessment=assessment,
                ).order_by('skill_category_id')],
            )
            response_obj.answers.all().delete()
            SkillScore.objects.filter(student=user, assessment=assessment).delete()
            was_retake = True
            response_obj.started_at = now
            response_obj.duration_seconds = None
            response_obj.expires_at = None
            response_obj.due_at_snapshot = None
            response_obj.extra_time_seconds = 0
            response_obj.submitted_at = None
            response_obj.retake_allowed = False
            response_obj.question_layout = build_question_layout(assessment)
            response_obj.status = StudentResponse.STATUS_IN_PROGRESS
            response_obj.stopped_reason = ''
            response_obj.stopped_reason_display = ''
            response_obj.stopped_at = None
            response_obj.violation_count = 0
            response_obj.violation_events = []
            response_obj.is_flagged = False
            response_obj.draft_answers = []
            response_obj.draft_revision = 0
            response_obj.interruption_events = []
            response_obj.retake_request_status = ''
            response_obj.retake_request_id = ''
            response_obj.retake_explanation = ''
            response_obj.retake_no_image_reason = ''
            response_obj.retake_image_key = ''
            response_obj.retake_requested_at = None
            response_obj.retake_reviewed_at = None
            response_obj.retake_reviewed_by = None
            response_obj.retake_review_note = ''
            response_obj.save(update_fields=[
                'started_at', 'duration_seconds', 'expires_at', 'due_at_snapshot', 'extra_time_seconds', 'submitted_at', 'retake_allowed', 'question_layout',
                'status', 'stopped_reason', 'stopped_reason_display', 'stopped_at',
                'violation_count', 'violation_events', 'is_flagged',
                'draft_answers', 'draft_revision', 'interruption_events', 'retake_request_status', 'retake_request_id',
                'retake_explanation', 'retake_no_image_reason', 'retake_image_key', 'retake_requested_at',
                'retake_reviewed_at', 'retake_reviewed_by', 'retake_review_note',
            ])
        else:
            update_fields = []
            if response_obj.started_at is None:
                response_obj.started_at = now
                update_fields.append('started_at')
            if not response_obj.question_layout:
                response_obj.question_layout = build_question_layout(assessment)
                update_fields.append('question_layout')
            if update_fields:
                response_obj.save(update_fields=update_fields)

        response_obj.assessment = assessment
        snapshot_timing(response_obj)

    if was_retake:
        recalculate_combined(user, assessment.batch)

    # Build question list (no correct answer revealed)
    q_list = []
    for q in ordered_questions(assessment, response_obj.question_layout):
        q_list.append({
            'id':            q.id,
            'question_text': q.question_text,
            'question_type': q.question_type,
            'category':      '',
            'choices': [
                {'id': choice.id, 'text': choice.choice_text}
                for choice in ordered_choices(q, response_obj.question_layout)
            ],
        })

    return Response({
        'response_id':    response_obj.id,
        'title':          assessment_title(numbers, assessment.id),
        'started_at':     response_obj.started_at,
        'time_limit_sec': response_obj.duration_seconds,
        'questions':      q_list,
        'draft_answers': response_obj.draft_answers,
        'draft_revision': response_obj.draft_revision,
        'interruption': interruption_state(response_obj),
        'status':         response_obj.status,
        **timing(response_obj),
    })


# ── POST /api/assessments/{id}/submit/ ───────────────────────────
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('attempt', 'activity', 'notifications')
@transaction.atomic
def assessment_submit(request, assessment_id):
    """
    Grade all answers, write SkillScore rows, generate recommendations.
    Body: { "answers": [ { "question_id": 1, "selected_choice_id": 5 }, ... ] }
    """
    from .scoring import score_submission, update_assessment_profile

    user = request.user
    assessment, access_error = _student_assessment(request, assessment_id, allow_overdue=True)
    if access_error is not None:
        return access_error

    answers_data = request.data.get('answers', [])
    if not isinstance(answers_data, list):
        return Response({'error': 'answers must be a list'}, status=400)
    categories   = list(SkillCategory.objects.filter(framework__isnull=True).all())

    # The row lock makes normal submit and integrity stop mutually exclusive.
    # Whichever request finalizes the attempt first wins.
    with transaction.atomic():
        Batch.objects.select_for_update().get(pk=assessment.batch_id)
        Assessment.objects.select_for_update().get(pk=assessment.id)
        assessment, access_error = _student_assessment(request, assessment_id, allow_overdue=True)
        if access_error is not None:
            return access_error
        try:
            response_obj = StudentResponse.objects.select_for_update().get(
                student=user,
                assessment=assessment,
            )
        except StudentResponse.DoesNotExist:
            return Response({'error': 'No in-progress attempt found. Call /start/ first.'}, status=400)

        response_obj.assessment = assessment
        check_attempt_identity(response_obj, request.data)
        if response_obj.status != StudentResponse.STATUS_IN_PROGRESS or response_obj.submitted_at is not None:
            return Response({'error': 'Assessment attempt is already finalized.'}, status=409)

        snapshot_timing(response_obj)
        now = timezone.now()
        current_timing = timing(response_obj, now)
        if request.data.get('auto_submit') is True and current_timing['remaining_seconds'] > 0:
            return Response({'error': 'This attempt still has time remaining.', 'code': 'attempt_time_remaining',
                             'status': response_obj.status, **current_timing}, status=409)
        interruption_review = interruption_state(response_obj)['review_required']
        if interruption_state(response_obj)['open_event'] and not interruption_review:
            return Response({'error': 'Return to the assessment and recover the interruption before submitting.', 'code': 'interruption_open'}, status=409)
        review_required = current_timing['review_required'] or interruption_review
        score_results = score_submission(response_obj, answers_data, categories)
        if review_required:
            mark_expired_for_review(response_obj, now)
            if interruption_review and not current_timing['review_required']:
                response_obj.stopped_reason = 'interruption_review'
                response_obj.stopped_reason_display = INTEGRITY_REASON_DISPLAYS['interruption_review']
                response_obj.save(update_fields=['stopped_reason', 'stopped_reason_display'])
        else:
            response_obj.submitted_at = now
            response_obj.status = StudentResponse.STATUS_SUBMITTED
            response_obj.is_flagged = False
            response_obj.save(update_fields=['submitted_at', 'status', 'is_flagged'])

    if not review_required:
        update_assessment_profile(user, assessment)
        title = assessment_title(assessment_numbers(user, assessment.batch), assessment.id)
        activity = record_action(
            user, 'assessment.submit', 'assessment', assessment.pk, assessment.batch_id,
            activity_description=f'Completed {title}',
            activity_key=f'submission:{response_obj.pk}:{response_obj.started_at.isoformat()}',
            response_id=response_obj.pk,
        )
    profile, progress, recommendations = recalculate_combined(user, assessment.batch)
    unlocked = combined_is_unlocked(user, assessment.batch, profile=profile, progress=progress)
    if not review_required and unlocked and assessment.is_required:
        from .notifications import notify_users
        notify_users([user.pk], source_key=f'results-ready:{assessment.batch_id}',
                     kind='results', title='Assessment results are ready',
                     destination='/student/results', batch_id=assessment.batch_id, activity=activity, live=False)

    return Response({
        'message':         EXPIRY_REVIEW_MESSAGE if review_required else 'Assessment submitted successfully.',
        'review_required': review_required,
        **serialize_attempt_integrity(response_obj),
        'scores':          score_results,
        'recommendations': recommendations[:5] if unlocked else [],
        'recommendations_locked': not unlocked,
        **progress,
    })


# ── POST /api/assessments/{id}/stop/ ──────────────────────────────
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('attempt')
@transaction.atomic
def assessment_stop(request, assessment_id):
    """Finalize an attempt after the first browser integrity rule is triggered."""
    from .scoring import score_submission

    user = request.user
    assessment, access_error = _student_assessment(request, assessment_id, allow_overdue=True)
    if access_error is not None:
        return access_error

    reason = request.data.get('reason', '')
    if reason not in INTEGRITY_REASON_DISPLAYS:
        return Response({'error': 'Invalid integrity stop reason.'}, status=400)
    answers_data = request.data.get('answers', [])
    if not isinstance(answers_data, list):
        return Response({'error': 'answers must be a list'}, status=400)
    # The grader validates every entry before persisting completed answers.
    # Do not filter malformed/duplicate/foreign inputs out of the payload here.

    detail = str(request.data.get('detail', '')).strip()[:120]
    base_display = INTEGRITY_REASON_DISPLAYS[reason]
    reason_display = f'{base_display} ({detail})' if detail else base_display
    categories = list(SkillCategory.objects.filter(framework__isnull=True).all())

    with transaction.atomic():
        Batch.objects.select_for_update().get(pk=assessment.batch_id)
        Assessment.objects.select_for_update().get(pk=assessment.id)
        assessment, access_error = _student_assessment(request, assessment_id, allow_overdue=True)
        if access_error is not None:
            return access_error
        try:
            response_obj = StudentResponse.objects.select_for_update().get(
                student=user,
                assessment=assessment,
            )
        except StudentResponse.DoesNotExist:
            return Response({'error': 'No in-progress attempt found. Call /start/ first.'}, status=400)

        response_obj.assessment = assessment
        check_attempt_identity(response_obj, request.data)

        # Stop retries are intentionally idempotent: never rescore or append events.
        if response_obj.status == StudentResponse.STATUS_STOPPED:
            return Response({
                'message': 'Assessment was already stopped.',
                'already_stopped': True,
                'review_required': response_obj.stopped_reason == EXPIRY_REVIEW_REASON,
                **serialize_attempt_integrity(response_obj),
            })
        if response_obj.status != StudentResponse.STATUS_IN_PROGRESS or response_obj.submitted_at is not None:
            return Response({'error': 'Assessment attempt is already finalized.'}, status=409)

        snapshot_timing(response_obj)
        stopped_at = timezone.now()
        review_required = timing(response_obj, stopped_at)['review_required']
        score_submission(response_obj, answers_data, categories)
        response_obj.status = StudentResponse.STATUS_STOPPED
        response_obj.submitted_at = stopped_at
        response_obj.stopped_at = stopped_at
        response_obj.stopped_reason = reason
        response_obj.stopped_reason_display = reason_display
        response_obj.violation_count = 1
        response_obj.violation_events = [{
            'reason': reason,
            'display': reason_display,
            'detail': detail,
            'occurred_at': request.data.get('occurred_at') or stopped_at.isoformat(),
            'recorded_at': stopped_at.isoformat(),
        }]
        response_obj.is_flagged = True
        response_obj.retake_allowed = False
        response_obj.save(update_fields=[
            'status', 'submitted_at', 'stopped_at', 'stopped_reason',
            'stopped_reason_display', 'violation_count', 'violation_events',
            'is_flagged', 'retake_allowed',
        ])
        if review_required:
            mark_expired_for_review(response_obj, stopped_at)

    profile, progress, recommendations = recalculate_combined(user, assessment.batch)
    unlocked = combined_is_unlocked(user, assessment.batch, profile=profile, progress=progress)
    return Response({
        'message': EXPIRY_REVIEW_MESSAGE if review_required else 'Assessment stopped and completed answers recorded.',
        'review_required': review_required,
        'scores_saved': True,
        'recommendations': recommendations[:5] if unlocked else [],
        'recommendations_locked': not unlocked,
        **progress,
        **serialize_attempt_integrity(response_obj),
    })


# ════════════════════════════════════════════════════════════════════════════
# INSTRUCTOR — Recommendations / Student Results
# ════════════════════════════════════════════════════════════════════════════

# ── GET /api/instructor/students/recommendations/ ─────────────────
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def instructor_student_recommendations(request):
    """
    Returns students in the instructor's ACTIVE batch with their top 3 recommended positions.
    Only shows the current cohort so the dashboard reflects live progress, not archived history.
    Used by InstructorDashboard.
    """
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)

    # ── Only pull from the active batch ───────────────────────────
    batches = managed_batches(request.user).filter(status='active')
    selected_batch = request.query_params.get('batch_id')
    if selected_batch:
        if not selected_batch.isdigit() or int(selected_batch) < 1:
            return Response({'error': 'Invalid batch_id'}, status=400)
        batches = batches.filter(pk=int(selected_batch))
        if not batches.exists():
            return Response({'error': 'Batch not found'}, status=404)
    elif request.user.role == 'admin':
        return admin_student_recommendations(request._request)
    active_batch = batches.first()
    if not active_batch:
        return Response([])  # No active batch → empty dashboard (not archived data)

    enrollments = list(
        BatchEnrollment.objects
        .filter(batch=active_batch)
        .select_related('student', 'batch')
    )
    student_ids = list({e.student_id for e in enrollments})
    profile_map = latest_competency_profiles(student_ids, batch=active_batch)
    response_map = {}
    for attempt in (
        StudentResponse.objects
        .filter(student_id__in=student_ids, assessment__batch=active_batch)
        .order_by('student_id', '-started_at', '-id')
    ):
        response_map.setdefault(attempt.student_id, attempt)

    # ── Bulk-load all recommendations ─────────────────────────────
    from collections import defaultdict
    all_recs = (
        eligible_recommendations(Recommendation.objects.filter(student_id__in=student_ids, batch=active_batch, is_current=True))
        .select_related('position', 'position__company')
        .order_by(*order_fields('student_id'))
    )
    recs_by_student = defaultdict(list)
    for r in all_recs:
        if len(recs_by_student[r.student_id]) < 3:
            recs_by_student[r.student_id].append(r)

    placements_by_student = _visible_placements_by_student(student_ids, batch=active_batch)

    # ── Bulk-load all skill scores ─────────────────────────────────
    all_scores = (
        SkillScore.objects
        .filter(student_id__in=student_ids, assessment__batch=active_batch)
        .select_related('skill_category')
    )
    scores_by_student = defaultdict(list)
    for sc in all_scores:
        scores_by_student[sc.student_id].append({'category': sc.skill_category.name, 'percentage': sc.percentage})
    combined_states = bulk_management_states([e.student for e in enrollments], active_batch)

    # ── Build the result using pre-loaded data ─────────────────────
    results = []
    for e in enrollments:
        student  = e.student
        combined_state, unlocked = combined_states[student.id]
        top_recs = recs_by_student.get(student.id, []) if unlocked else []
        attempt = response_map.get(student.id)
        # Normalise to the shape InstructorDashboard expects
        top_one  = top_recs[0] if top_recs else None
        results.append({
            'id':          student.id,
            'student_id':  student.id,
            'student_name': student.name,
            'name':        student.name,
            'email':       student.email,
            'school_id':   student.school_id,
            'course':      student.course,
            'photo_url':   student.photo_url,
            'has_submitted': combined_state.get('competency_locked', not unlocked) is False,
            **combined_state,
            'retake_allowed': attempt.retake_allowed if attempt else False,
            **serialize_attempt_integrity(attempt),
            'skill_scores': ({sc['category']: sc['percentage'] for sc in combined_state['combined_category_scores']}
                             if unlocked else {sc['category']: sc['percentage'] for sc in scores_by_student.get(student.id, [])}),
            'competency_profile': serialize_competency_profile(profile_map.get(student.id)),
            'batch':       {'id': e.batch.id, 'name': e.batch.name},
            'address':     student.address or {},
            'placement':   _serialize_placement_visibility(
                placements_by_student.get(student.id), include_unplaced=True,
            ),
            'top_recommendations': [
                {**api_fields(r),
                    'position':    r.position.title,
                    'company':     r.position.company.name,
                    **image_fields(r.position.company, 'company_'),
                    'match_score': r.match_score,
                    'category_score_component': r.category_score_component,
                    'nlp_score_component': r.nlp_score_component,
                    'location_score_component': r.location_score_component,
                    'model_used': r.model_used,
                    'distance_km': r.distance_km,
                    'lat':         r.position.company.location_lat,
                    'lng':         r.position.company.location_lng,
                }
                for r in top_recs
            ],
        })

    return Response(results)


# ── GET /api/instructor/companies/ ───────────────────────────────
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def instructor_companies(request):
    """
    Returns companies with openings available to the instructor's active batches.
    For each position, includes matched students from this instructor's batches,
    sorted by match score descending.
    """
    if request.user.role not in ('instructor', 'admin'):
        return Response({'error': 'Forbidden'}, status=403)

    # Students belonging to this instructor's batches
    batches = managed_batches(request.user)
    enrollments = list(BatchEnrollment.objects.filter(batch__in=batches)
        .select_related('batch__framework', 'student'))

    student_batch_info = {}
    active_cohorts = {}
    for e in enrollments:
        student_batch_info[(e.student_id, e.batch_id)] = {
            'name': e.batch.name,
            'status': e.batch.status
        }
        if e.batch.status == 'active':
            active_cohorts.setdefault(e.batch_id, []).append(e)
    student_ids = list({student_id for student_id, _ in student_batch_info})
    catalogs = {}
    unlocked_batches = set()
    for batch_id, cohort in active_cohorts.items():
        states = bulk_management_states([e.student for e in cohort], cohort[0].batch,
            include_history=False, summary_only=True, catalog_cache=catalogs)
        unlocked_batches.update((student_id, batch_id) for student_id, (_, unlocked) in states.items() if unlocked)

    # Bulk-load all recommendations for those students
    from collections import defaultdict
    all_recs = (
        eligible_recommendations(Recommendation.objects.filter(student_id__in=student_ids, is_current=True))
        .select_related('student', 'position')
        .order_by(*candidate_order_fields())
    )
    recs_by_position = defaultdict(list)
    for r in all_recs:
        if (r.student_id, r.batch_id) in unlocked_batches:
            recs_by_position[r.position_id].append(r)

    openings = active_positions().order_by('title', 'id')
    if request.user.role == 'instructor':
        program_ids = batches.filter(status='active').values_list('program_id', flat=True)
        openings = for_programs(openings, program_ids)
    companies = (
        Company.objects.filter(archived_at__isnull=True)
        .prefetch_related(Prefetch('positions', queryset=openings.prefetch_related('requirements__skill_category')))
        .order_by('name')
    )

    result = []
    for company in companies:
        positions_data = []
        for pos in company.positions.all():
            matched = [
                {**api_fields(r),
                    'id':          r.student.id,
                    'name':        r.student.name,
                    'school_id':   r.student.school_id,
                    'course':      r.student.course,
                    'photo_url':   r.student.photo_url,
                    'match_score': round(float(r.match_score), 1),
                    'category_score_component': round(float(r.category_score_component), 1),
                    'nlp_score_component': round(float(r.nlp_score_component), 1),
                    'location_score_component': round(float(r.location_score_component), 1),
                    'model_used': r.model_used,
                    'distance_km': r.distance_km,
                    'batch_name':  student_batch_info.get((r.student_id, r.batch_id), {}).get('name', ''),
                    'batch_status': student_batch_info.get((r.student_id, r.batch_id), {}).get('status', 'active'),
                }
                for r in recs_by_position.get(pos.id, [])
            ]
            positions_data.append({
                'id':              pos.id,
                'title':           pos.title,
                'description':     pos.description,
                'slots':           pos.slots_available,
                'tags':            pos.tags or [],
                'requirements': {
                    requirement.skill_category.name: requirement.required_percentage
                    for requirement in pos.requirements.all()
                },
                'matched_students': matched,
                'matched_count':   len(matched),
            })
        if not positions_data:
            continue
        result.append({
            'id':            company.id,
            'name':          company.name,
            **image_fields(company),
            'address':       company.address or {},
            'lat':           company.location_lat,
            'lng':           company.location_lng,
            'positions':     positions_data,
            'total_matched': sum(p['matched_count'] for p in positions_data),
        })

    return Response(result)


# ── PATCH /api/instructor/companies/<co_id>/ ────────────────────────
@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
@notify_changes('catalog')
@placement_catalog_lock
def instructor_company_edit(request, co_id):
    """
    Compatibility endpoint for admins editing a partner and its position details.
    Accepts:
      { name, address, lat, lng,
        positions: [{ id, title, slots, tags }] }
    """
    if request.user.role != 'admin':
        return Response({'error': 'Only admins can edit shared partners and positions.'}, status=403)

    data = company_fields(company_data(request), partial=True)
    with CompanyImageChange(request, data) as image_change:
        with transaction.atomic():
            try:
                company = Company.objects.select_for_update().get(id=co_id)
            except Company.DoesNotExist:
                return Response({'error': 'Not found'}, status=404)

            if company.archived_at:
                return Response({'error': 'Restore this partner before editing it.'}, status=409)
            # Validate all positions before uploading or persisting any changes.
            positions, seen = [], set()
            for pos_data in data.get('positions', []):
                position_id = pos_data.get('id')
                if type(position_id) is not int or position_id <= 0 or position_id in seen:
                    invalid('positions', 'Every position needs a unique positive integer id.')
                seen.add(position_id)
                if set(pos_data) & {'requirements', 'eligible_program_ids', 'category_requirements'}:
                    invalid('requirements', 'Use the admin position endpoint to change eligibility or requirements.')
                values = position_data(pos_data, partial=True)
                try:
                    pos = company.positions.select_for_update().get(id=position_id)
                except Position.DoesNotExist:
                    invalid('positions', 'Position does not belong to this partner.')
                if pos.archived_at:
                    return Response({'error': 'Restore this position before editing it.'}, status=409)
                requested_slots = values.get('slots_available', pos.slots_available)
                approved_count = allocated_approvals(position=pos).count()
                if requested_slots < approved_count:
                    return Response({'error': 'slots cannot be lower than the approved placement count.',
                                     'position_id': pos.id, 'approved_count': approved_count}, status=409)
                positions.append((pos, values))

            if 'name' in data: company.name = data['name']
            if 'address' in data: company.address = data['address']
            if 'lat' in data: company.location_lat = data['lat']
            if 'lng' in data: company.location_lng = data['lng']
            image_change.save(company)
            for pos, values in positions:
                for field, value in values.items():
                    setattr(pos, field, value)
                pos.save()

    return Response({'ok': True, 'id': company.id, 'name': company.name, **image_fields(company)})


# ── GET /api/student/results/ ─────────────────────────────────────
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_results(request):
    """Returns the student's own skill scores + ranked recommendations."""
    user = request.user
    if user.role != 'student':
        return Response({'error': 'Students only'}, status=403)

    assessment_id = request.query_params.get('assessment_id')
    if assessment_id:
        assessment, access_error = _student_assessment(request, assessment_id, require_available=False)
        if access_error is not None:
            return access_error
    else:
        enrollment = current_enrollment(user)
        if enrollment is None:
            return Response({'error': 'not_enrolled'}, status=404)
        assessments = Assessment.objects.filter(batch=enrollment.batch)
        if assessments.count() > 1:
            return Response({'error': 'assessment_id is required for this batch'}, status=409)
        assessment = assessments.first()
        if assessment is None:
            return Response({
                'skill_scores': [], 'recommendations': [], 'competency_profile': None,
                'assessment': None, 'recommendations_locked': True,
                'active_model': RecommendationConfiguration.current_model(),
                'placement': _serialize_placement_visibility(_approved_student_placement(user.id)),
                **required_progress(user, enrollment.batch),
            })
        assessment, access_error = _student_assessment(request, assessment.id, require_available=False)
        if access_error is not None:
            return access_error
    latest = (StudentResponse.objects.filter(
        student=user, assessment=assessment, submitted_at__isnull=False,
        status__in=[StudentResponse.STATUS_SUBMITTED, StudentResponse.STATUS_STOPPED],
    ).select_related('assessment').first())
    if latest is None:
        return Response({'error': 'Finalized attempt not found'}, status=404)
    combined_profile, progress, unlocked = ensure_combined(user, assessment.batch)
    skill_scores = SkillScore.objects.filter(student=user, assessment=assessment).select_related('skill_category')
    recommendations = (
        eligible_recommendations(Recommendation.objects.filter(student=user, batch=assessment.batch, is_current=True))
        .select_related('position', 'position__company')
        .order_by(*order_fields())
    )
    competency_profile = (
        StudentCompetencyProfile.objects
        .filter(student=user, assessment=latest.assessment)
        .first()
        if latest else None
    )
    approved_placement = _approved_student_placement(user.id)

    numbers = assessment_numbers(user, assessment.batch)
    return Response({
        'assessment': {
            'id': assessment.id, 'title': assessment_title(numbers, assessment.id),
            'publication_status': assessment.publication_status,
            'attempt_status': latest.status, 'submitted_at': latest.submitted_at,
            'stopped_reason_display': latest.stopped_reason_display,
            'is_required': assessment.is_required,
            'include_in_competency': assessment.include_in_competency,
        },
        'skill_scores': [
            {
                'category':   ss.skill_category.name,
                'raw_score':  ss.raw_score,
                'max_score':  ss.max_score,
                'percentage': ss.percentage,
                'tag':        get_qualitative_tag(ss.percentage),
            }
            for ss in skill_scores.order_by('-percentage')
        ],
        'recommendations': [serialize_recommendation(r) for r in recommendations] if unlocked else [],
        'recommendations_locked': not unlocked,
        'combined_profile_finalized': bool(combined_profile and unlocked),
        'competency_profile': serialize_competency_profile(competency_profile, include_nlp_text=False),
        'active_model': RecommendationConfiguration.current_model(),
        'placement': _serialize_placement_visibility(approved_placement),
        **progress,
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_combined_results(request):
    """Current batch final result, separate from one assessment's scores."""
    user = request.user
    if user.role != 'student':
        return Response({'error': 'Students only'}, status=403)
    enrollment = current_enrollment(user)
    if enrollment is None:
        return Response({'error': 'not_enrolled'}, status=404)
    batch = enrollment.batch
    profile, progress, unlocked = ensure_combined(user, batch)
    evidence_unlocked = unlocked or combined_is_unlocked(user, batch, profile=profile, progress=progress, require_current_ranking=False)
    included_ids = profile.included_assessment_ids if profile else []
    numbers = assessment_numbers(user, batch)
    recommendations = eligible_recommendations(Recommendation.objects.filter(
        student=user, batch=batch, is_current=True,
    )).select_related('position', 'position__company').prefetch_related(Prefetch(
        'position__requirements', queryset=PositionRequirement.objects.select_related('skill_category'),
    )).order_by(*order_fields()) if unlocked else []
    combined_scores = serialize_combined_scores(user, batch) if evidence_unlocked else []
    overall_raw = sum(score['raw_score'] for score in combined_scores)
    overall_max = sum(score['max_score'] for score in combined_scores)
    return Response({
        'batch': {'id': batch.id, 'name': batch.name},
        'combined_category_scores': combined_scores,
        'overall_raw_score': overall_raw if evidence_unlocked else None,
        'overall_max_score': overall_max if evidence_unlocked else None,
        'overall_percentage': round(overall_raw / overall_max * 100, 2) if overall_max else None,
        'combined_competency_profile': serialize_combined_profile(profile) if evidence_unlocked else None,
        'included_assessments': [{'id': aid, 'title': assessment_title(numbers, aid)}
                                 for aid in sorted(included_ids, key=lambda aid: numbers.get(aid, float('inf')))] if evidence_unlocked else [],
        'is_finalized': evidence_unlocked,
        'competency_locked': not evidence_unlocked,
        'recommendations_locked': not unlocked,
        'recommendations_stale': recommendations_stale(profile, user, batch=batch),
        'recommendations': [serialize_recommendation(rec) for rec in recommendations],
        'active_model': profile.active_model if evidence_unlocked else RecommendationConfiguration.current_model(),
        'model_used': profile.model_used if evidence_unlocked else None,
        'generated_at': profile.generated_at if evidence_unlocked else None,
        'placement': _serialize_placement_visibility(_approved_student_placement(user.id)),
        **progress,
    })


# ── GET /api/student/results/review/ ─────────────────────────────
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_results_review(request):
    """
    Returns the student's submitted answers and their graded correctness.
    The answer key is never serialized.
    """
    user = request.user
    if user.role != 'student':
        return Response({'error': 'Students only'}, status=403)

    assessment_id = request.query_params.get('assessment_id')
    if assessment_id:
        assessment, access_error = _student_assessment(request, assessment_id, require_available=False)
        if access_error is not None:
            return access_error
    else:
        enrollment = current_enrollment(user)
        if enrollment is None:
            return Response({'error': 'not_enrolled'}, status=404)
        assessments = Assessment.objects.filter(batch=enrollment.batch)
        if assessments.count() > 1:
            return Response({'error': 'assessment_id is required for this batch'}, status=409)
        assessment = assessments.first()
        if assessment is None:
            return Response({'error': 'Assessment not found'}, status=404)
        assessment, access_error = _student_assessment(request, assessment.id, require_available=False)
        if access_error is not None:
            return access_error
    latest_response = StudentResponse.objects.filter(
        student=user, assessment=assessment, submitted_at__isnull=False,
        status__in=[StudentResponse.STATUS_SUBMITTED, StudentResponse.STATUS_STOPPED],
    ).first()
    if not latest_response:
        return Response({'error': 'Finalized attempt not found'}, status=404)

    questions = ordered_questions(
        latest_response.assessment,
        latest_response.question_layout,
    )
    submitted = {
        ra.question_id: ra
        for ra in ResponseAnswer.objects.filter(response=latest_response)
            .select_related('selected_choice')
    }

    q_list = []
    answers = {}

    for q in questions:
        correct_choice = q.choices.filter(is_correct=True).first()
        is_ident = q.question_type == 'identification'
        ra = submitted.get(q.id)

        q_dict = {
            'id':            q.id,
            'question_text': q.question_text,
            'question_type': q.question_type,
            'category':      q.skill_category.name if q.skill_category else '',
        }
        if is_ident:
            q_dict['choices']      = []
        else:
            q_dict['choices'] = [
                {'id': c.id, 'text': c.choice_text}
                for c in ordered_choices(q, latest_response.question_layout)
            ]
        q_list.append(q_dict)

        if ra:
            answers[str(q.id)] = {
                'selected_choice_id': ra.selected_choice_id if not is_ident else None,
                'text_answer':        ra.text_answer if is_ident else '',
                'submitted_answer_correct': bool(correct_choice and (
                    ra.text_answer.strip().casefold() == correct_choice.choice_text.strip().casefold()
                    if is_ident else ra.selected_choice_id == correct_choice.id
                )),
            }

    return Response({'questions': q_list, 'answers': answers})


# ── GET /api/student/companies/ ───────────────────────────────────
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_companies(request):
    """
    Returns eligible partner companies with positions and match scores.
    Used for the 'Browse all companies' tab on the Results page.
    """
    user = request.user
    if user.role != 'student':
        return Response({'error': 'Students only'}, status=403)

    enrollment = current_enrollment(user)
    if enrollment is None:
        return Response({'error': 'not_enrolled'}, status=404)
    _, progress, unlocked = ensure_combined(user, enrollment.batch)
    user_recs = {
        r.position_id: r
        for r in eligible_recommendations(Recommendation.objects.filter(student=user, batch=enrollment.batch, is_current=True))
        if unlocked
    }

    openings = for_programs(active_positions(), [enrollment.batch.program_id])
    companies = (
        Company.objects.filter(archived_at__isnull=True)
        .prefetch_related(Prefetch('positions', queryset=openings.prefetch_related('requirements__skill_category')))
        .all()
    )

    result = []
    for company in companies:
        positions = []
        for position in company.positions.all():
            recommendation = user_recs.get(position.id)
            positions.append({
                'id': position.id,
                'title': position.title,
                'description': position.description,
                'slots': position.slots_available,
                'match_score': getattr(recommendation, 'match_score', None),
                'nlp_score_component': getattr(recommendation, 'nlp_score_component', None),
                'location_score_component': getattr(recommendation, 'location_score_component', None),
                **api_fields(recommendation),
                'tags': [req.skill_category.name for req in position.requirements.all()] + list(position.tags or []),
            })
        if not positions:
            continue
        result.append({
            'id':       company.id,
            'name':     company.name,
            **image_fields(company),
            'address':  ', '.join(filter(None, [
                (company.address or {}).get('barangay', ''),
                (company.address or {}).get('city', ''),
                (company.address or {}).get('province', ''),
            ])) or None,
            'lat':       company.location_lat,
            'lng':       company.location_lng,
            'positions': positions,
        })
    return Response(result)


# ── GET /api/admin/students/recommendations/ ──────────────────────
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_student_recommendations(request):
    """Admin-wide view: all students with their top recommendations."""
    if request.user.role != 'admin':
        return Response({'error': 'Admins only'}, status=403)

    students = list(User.objects.filter(role='student', is_active=True))
    current_by_student, management_states = admin_current_management_states(students)
    student_ids = [s.id for s in students]
    profile_map = latest_competency_profiles(student_ids)

    # ── Bulk-load ALL recommendations in ONE query ────────────────────
    all_recs = (
        eligible_recommendations(Recommendation.objects.filter(student_id__in=student_ids, is_current=True))
        .select_related('position', 'position__company', 'student')
        .order_by(*order_fields('student_id'))
    )

    # Group top-3 per student
    from collections import defaultdict
    recs_by_student = defaultdict(list)
    for r in all_recs:
        recs_by_student[r.student_id].append(r)

    # Also get instructor names via batch enrollments
    enrollments = (
        BatchEnrollment.objects
        .filter(student_id__in=student_ids)
        .select_related('batch', 'batch__instructor')
    )
    instructor_by_student = {}
    for e in enrollments:
        if e.student_id not in instructor_by_student:
            instructor_by_student[e.student_id] = e.batch.instructor.name if e.batch.instructor else ''

    results = []
    for student in students:
        enrollment = current_by_student.get(student.id)
        combined_state, unlocked = management_states.get(student.id, ({
            'recommendations_locked': True, 'combined_category_scores': [],
            'combined_competency_profile': None, 'assessment_results': [],
            'has_required_assessments': False, 'all_required_completed': False,
            'completed_required_count': 0, 'total_required_count': 0,
            'remaining_required_count': 0,
        }, False))
        top_recs = [r for r in recs_by_student.get(student.id, []) if enrollment and r.batch_id == enrollment.batch_id][:3] if unlocked else []
        top_one  = top_recs[0] if top_recs else None
        results.append({
            'id':               student.id,
            'student_name':     student.name,
            'email':            student.email,
            'school_id':        student.school_id,
            'course':           student.course,
            'photo_url':        student.photo_url,
            'instructor_name':  instructor_by_student.get(student.id, ''),
            'has_submitted':    combined_state.get('competency_locked', not unlocked) is False,
            **combined_state,
            'top_match_score':  round(top_one.match_score, 2) if top_one else None,
            **top_api_fields(top_one),
            'top_position_name': top_one.position.title if top_one else None,
            'top_company_name':  top_one.position.company.name if top_one else None,
            'competency_profile': serialize_competency_profile(profile_map.get(student.id)),
            'student': {
                'id':        student.id,
                'name':      student.name,
                'email':     student.email,
                'school_id': student.school_id,
                'course':    student.course,
                'photo_url': student.photo_url,
            },
            'top_recommendations': [
                {**api_fields(r),
                    'position':    r.position.title,
                    'company':     r.position.company.name,
                    **image_fields(r.position.company, 'company_'),
                    'match_score': r.match_score,
                    'category_score_component': r.category_score_component,
                    'nlp_score_component': r.nlp_score_component,
                    'location_score_component': r.location_score_component,
                    'model_used': r.model_used,
                    'distance_km': r.distance_km,
                }
                for r in top_recs
            ],
        })

    return Response(results)


# ════════════════════════════════════════════════════════════════════════════
# ADMIN — Dashboard / Users
# ════════════════════════════════════════════════════════════════════════════

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_stats(request):
    if request.user.role != 'admin':
        return Response({'error': 'Admins only'}, status=403)

    total_students = User.objects.filter(role='student', is_active=True).count()
    total_companies = Company.objects.filter(archived_at__isnull=True).count()
    open_positions = Position.objects.filter(archived_at__isnull=True, company__archived_at__isnull=True).aggregate(total=Sum('slots_available')).get('total') or 0
    recommendations_made = current_recommendations().count()
    publication_counts = {row['publication_status']: row['total'] for row in Assessment.objects.values('publication_status').annotate(total=Count('id'))}
    enrollments = (BatchEnrollment.objects.filter(batch__status='active', student__is_active=True)
                   .select_related('batch').order_by('student_id', '-enrolled_at', '-id'))
    current_batches = {}
    for enrollment in enrollments:
        current_batches.setdefault(enrollment.student_id, enrollment.batch_id)
    required_by_batch = {}
    for assessment_id, batch_id in Assessment.objects.filter(
        batch_id__in=set(current_batches.values()), publication_status='published',
        is_required=True, include_in_competency=True,
    ).values_list('id', 'batch_id'):
        required_by_batch.setdefault(batch_id, set()).add(assessment_id)
    submitted_by_student = {}
    for student_id, assessment_id in StudentResponse.objects.filter(
        student_id__in=current_batches, status=StudentResponse.STATUS_SUBMITTED,
        submitted_at__isnull=False, is_flagged=False,
    ).values_list('student_id', 'assessment_id'):
        submitted_by_student.setdefault(student_id, set()).add(assessment_id)
    completed_ids = {student_id for student_id, batch_id in current_batches.items()
                     if required_by_batch.get(batch_id) and
                     required_by_batch[batch_id].issubset(submitted_by_student.get(student_id, set()))}
    completed_students = len(completed_ids)
    finalized_pairs = set(CombinedCompetencyProfile.objects.filter(
        student_id__in=completed_ids, batch_id__in=set(current_batches.values()), is_finalized=True,
    ).values_list('student_id', 'batch_id'))
    unlocked_students = sum((student_id, current_batches[student_id]) in finalized_pairs for student_id in completed_ids)
    placed_ids = set(allocated_approvals(student_id__in=current_batches).values_list('student_id', flat=True))
    stopped_or_flagged = StudentResponse.objects.filter(Q(status=StudentResponse.STATUS_STOPPED) | Q(is_flagged=True)).count()
    retake_approved = StudentResponse.objects.filter(retake_allowed=True).count()

    return Response({
        'total_students': total_students,
        'total_companies': total_companies,
        'open_positions': open_positions,
        'recommendations_made': recommendations_made,
        'total_assessments': Assessment.objects.count(),
        'published_assessments': publication_counts.get('published', 0),
        'draft_assessments': publication_counts.get('draft', 0),
        'closed_assessments': publication_counts.get('closed', 0),
        'completed_required_students': completed_students,
        'in_progress_students': len(current_batches) - completed_students,
        'required_completion_rate': round(100 * completed_students / len(current_batches), 1) if current_batches else 0,
        'stopped_or_flagged_attempts': stopped_or_flagged,
        'retakes_approved': retake_approved,
        'final_profiles_generated': CombinedCompetencyProfile.objects.filter(is_finalized=True, batch__status='active').count(),
        'recommendations_unlocked_students': unlocked_students,
        'unplaced_students': len(current_batches) - len(placed_ids),
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_users(request):
    if request.user.role != 'admin':
        return Response({'error': 'Admins only'}, status=403)

    from .collection_queries import admin_collection, detail_student_id
    if 'page' in request.query_params:
        return Response(admin_collection(request.query_params))
    student_id = detail_student_id(request.query_params)
    if student_id is not None and not User.objects.filter(pk=student_id, role='student').exists():
        return Response({'error': 'Student not found'}, status=404)
    return Response(_admin_users_payload([student_id] if student_id is not None else None))


def _admin_users_payload(user_ids=None, *, include_history=True):
    users = User.objects.prefetch_related('program_assignments__program__institute')
    if user_ids is not None:
        users = users.filter(id__in=user_ids)
    students            = list(users.filter(role='student', is_active=True).order_by('name', 'id'))
    current_by_student, management_states = admin_current_management_states(students, include_history=include_history)
    instructors         = list(users.filter(role='instructor', is_active=True, is_approved=True).order_by('name', 'id'))
    pending_instructors = list(users.filter(role='instructor', is_active=True, is_approved=False).order_by('name', 'id'))

    # ── Bulk-load top recs for all students in ONE query ─────────────
    student_ids = [s.id for s in students]
    profile_map = latest_competency_profiles(student_ids)
    all_recs = (
        eligible_recommendations(Recommendation.objects.filter(student_id__in=student_ids, is_current=True))
        .select_related('position', 'position__company')
        .prefetch_related('position__requirements__skill_category')
        .order_by(*order_fields('student_id'))
    )
    top_rec_by_student = {}
    recs_by_student = {}
    for r in all_recs:
        top_rec_by_student.setdefault((r.student_id, r.batch_id), r)
        bucket = recs_by_student.setdefault((r.student_id, r.batch_id), [])
        if len(bucket) < 3:
            bucket.append(r)
    placements_by_student = _visible_placements_by_student(student_ids)

    response_by_student = {}
    for attempt in (
        StudentResponse.objects
        .filter(student_id__in=student_ids)
        .order_by('student_id', '-started_at', '-id')
    ):
        response_by_student.setdefault(attempt.student_id, attempt)

    # ── Bulk-load instructor names for students ──────────────────────
    enrollments = (
        BatchEnrollment.objects
        .filter(student_id__in=student_ids)
        .select_related('batch', 'batch__instructor')
    )
    instructor_by_student = {}
    for e in enrollments:
        if e.student_id not in instructor_by_student and e.batch.instructor:
            instructor_by_student[e.student_id] = e.batch.instructor.name

    students_out = []
    for s in students:
        attempt = response_by_student.get(s.id)
        enrollment = current_by_student.get(s.id)
        combined_state, unlocked = management_states.get(s.id, ({
            'recommendations_locked': True, 'combined_category_scores': [],
            'combined_competency_profile': None, 'assessment_results': [],
            'has_required_assessments': False, 'all_required_completed': False,
            'completed_required_count': 0, 'total_required_count': 0,
            'remaining_required_count': 0,
        }, False))
        top_rec = top_rec_by_student.get((s.id, enrollment.batch_id)) if enrollment and unlocked else None
        student_status = (
            'stopped' if attempt and attempt.status == StudentResponse.STATUS_STOPPED
            else 'completed' if combined_state.get('competency_locked', not unlocked) is False
            else 'pending'
        )
        students_out.append({
            'id':               s.id,
            'name':             s.name,
            'email':            s.email,
            'student_id':       s.school_id or '',
            'course':           s.course or '',
            'batch':            {'id': enrollment.batch_id, 'name': enrollment.batch.name} if enrollment else None,
            'instructor':       enrollment.batch.instructor.name if enrollment and enrollment.batch.instructor else instructor_by_student.get(s.id, 'TBD'),
            'status':           student_status,
            **combined_state,
            'top_match_score':  round(top_rec.match_score, 2) if top_rec else None,
            **top_api_fields(top_rec),
            'top_position_name': top_rec.position.title if top_rec else None,
            'top_company_name':  top_rec.position.company.name if top_rec else None,
            'top_recommendations': [serialize_recommendation(r) for r in recs_by_student.get((s.id, enrollment.batch_id), [])] if enrollment and unlocked else [],
            'retake_allowed':    attempt.retake_allowed if attempt else False,
            **serialize_attempt_integrity(attempt),
            'address':           s.address or {},
            'placement':         _serialize_placement_visibility(placements_by_student.get(s.id), include_unplaced=True),
            'photo_url':         s.photo_url,
            'competency_profile': serialize_competency_profile(profile_map.get(s.id)),
        })

    return {
        'students':            students_out,
        'instructors':         [instructor_payload(i) for i in instructors],
        'pending_instructors': [instructor_payload(i) for i in pending_instructors],
        'archived_instructors': [instructor_payload(i) for i in users.filter(role='instructor', is_active=False).order_by('name', 'id')],
        'archived_students': [{
            'id': s.id, 'name': s.name, 'email': s.email, 'student_id': s.school_id,
            'course': s.course, 'photo_url': s.photo_url, 'address': s.address,
            'is_active': False, 'status': 'archived', 'recommendations_locked': True,
        } for s in users.filter(role='student', is_active=False).order_by('name', 'id')],
    }


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('users')
@transaction.atomic
def admin_instructors(request):
    if request.user.role != 'admin':
        return Response({'error': 'Admins only'}, status=403)

    if not isinstance(request.data, dict):
        return Response({'error': 'Instructor details must be an object.'}, status=400)
    defaults = {'department': '', 'courses': ''}
    fields = {}
    for field, limit in [('email', 254), ('name', 255), ('instructor_id', 20), ('department', 255), ('courses', 100)]:
        value = request.data.get(field, defaults.get(field, ''))
        if not isinstance(value, str) or len(value.strip()) > limit:
            return Response({'error': f'{field} must be text with at most {limit} characters.', 'field': field}, status=400)
        fields[field] = value.strip()
    email, name, instructor_id = fields['email'].lower(), fields['name'], fields['instructor_id']
    department, courses = fields['department'], fields['courses']
    method = request.data.get('login_method', 'google')
    if method not in ('google', 'manual'):
        return Response({'error': 'Choose Google or manual sign-in.', 'field': 'login_method'}, status=400)
    if method == 'manual':
        from .account_credentials import account_mail_available, invite_manual
        if not account_mail_available():
            return Response({'error': 'Manual invitations are currently unavailable.'}, status=503)

    try:
        validate_email(email)
    except DjangoValidationError:
        return Response({'error': 'Enter a valid instructor email address.', 'field': 'email'}, status=400)
    if method == 'google' and not email.endswith('@dnsc.edu.ph'):
        return Response({'error': 'Google login requires a @dnsc.edu.ph email.', 'field': 'email'}, status=400)
    if not name:
        return Response({'error': 'name is required'}, status=400)
    if not instructor_id:
        return Response({'error': 'instructor_id is required'}, status=400)

    if User.objects.filter(email__iexact=email).exists():
        return Response({'error': 'Email already exists'}, status=409)
    if User.objects.filter(school_id=instructor_id).exists():
        return Response({'error': 'Instructor ID already exists'}, status=409)

    program = None
    if 'program_id' in request.data:
        from .program_scope import active_program
        program = active_program(request.user, request.data['program_id'], lock=True)
        department, courses = program.institute.name, program.code

    try:
        with transaction.atomic():
            user = User.objects.create(
                email=email,
                name=name,
                role='instructor',
                school_id=instructor_id,
                course=courses,
                department=department,
                is_approved=True,
                is_active=True,
            )
            user.set_unusable_password()
            user.save(update_fields=['password'])
            if method == 'manual':
                invite_manual(user, actor=request.user)
            activity = record_action(request.user, 'account.instructor_added', 'user', user.pk,
                                     activity_description='Added an instructor')
            from .notifications import notify_users
            notify_users([user.pk], source_key=f'instructor-added:{user.pk}', kind='enrollment',
                         title='Your instructor access was approved', destination='/instructor/dashboard',
                         activity=activity)
            if program:
                from .models import InstructorAssignment
                assignment = InstructorAssignment.objects.create(instructor=user, program=program,
                    created_by=request.user, updated_by=request.user)
                record_action(request.user, 'instructor.assignment.create', 'instructor_assignment', assignment.id,
                    instructor_id=user.id, program_id=program.id, institute_id=program.institute_id)
    except IntegrityError:
        # Query only after the failed savepoint has rolled back. Another admin
        # may have claimed either unique identity since the checks above.
        if User.objects.filter(email__iexact=email).exists():
            return Response({'error': 'Email already exists'}, status=409)
        if User.objects.filter(school_id=instructor_id).exists():
            return Response({'error': 'Instructor ID already exists'}, status=409)
        raise

    frontend_url = getattr(settings, 'FRONTEND_URL', 'https://skill-bridge-six-psi.vercel.app')
    html_body = get_instructor_email_html(name, frontend_url, instructor_id, department)
    email_queued = method == 'manual' or send_instructor_email(
        user,
        subject='SkillBridge Instructor Access Approved',
        body=(
            f'Hello {name},\n\n'
            'You were added as an instructor in SkillBridge.\n'
            'You can now log in using your DNSC Google account.\n\n'
            f'Login page: {frontend_url}/login\n'
            f'Instructor ID: {instructor_id}\n'
            f'Department: {department}\n'
        ),
        html_body=html_body
    )

    return Response({
        **instructor_payload(user),
        'id': user.id,
        'name': user.name,
        'email': user.email,
        'instructor_id': user.school_id,
        'department': department,
        'courses': user.course,
        'is_approved': user.is_approved,
        'login_method': user.sign_in_method,
        'email_queued': email_queued,
        'email_sent': False,
    }, status=201)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('users')
@transaction.atomic
def admin_approve_instructor(request, user_id):
    if request.user.role != 'admin':
        return Response({'error': 'Admins only'}, status=403)

    try:
        user = User.objects.select_for_update().get(id=user_id, role='instructor')
    except User.DoesNotExist:
        return Response({'error': 'Instructor not found'}, status=404)

    if not user.is_active:
        return Response({'error': 'Restore this archived account before approving it.'}, status=409)
    if user.is_approved:
        return Response({'id': user.id, 'is_approved': True, 'already_approved': True,
                         'email_queued': False, 'email_sent': False})

    user.is_approved = True
    user.save(update_fields=['is_approved'])

    frontend_url = getattr(settings, 'FRONTEND_URL', 'https://skill-bridge-six-psi.vercel.app')
    html_body = get_instructor_email_html(user.name, frontend_url)
    email_queued = send_instructor_email(
        user,
        subject='SkillBridge Instructor Access Approved',
        body=(
            f'Hello {user.name},\n\n'
            'Your instructor access has been approved in SkillBridge.\n'
            'You can now log in using your DNSC Google account.\n\n'
            f'Login: {frontend_url}/login\n'
        ),
        html_body=html_body
    )

    return Response({'ok': True, 'email_queued': email_queued, 'email_sent': False})


# ════════════════════════════════════════════════════════════════════════════
# ADMIN — Companies & Positions
# ════════════════════════════════════════════════════════════════════════════

# ── GET /api/admin/companies/   POST /api/admin/companies/ ────────
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@notify_changes('catalog')
def admin_companies(request):
    if request.user.role != 'admin':
        return Response({'error': 'Admins only'}, status=403)

    if request.method == 'GET':
        companies = Company.objects.prefetch_related(
            'positions__eligible_programs__institute', 'positions__requirements__skill_category__framework'
        )
        occupied = dict(allocated_approvals().values('position_id').annotate(total=Count('id')).values_list('position_id', 'total'))

        data = []
        for co in companies:
            positions = [{**catalog_position_payload(position),
                          'approved_count': occupied.get(position.pk, 0),
                          'remaining_slots': max(0, position.slots_available - occupied.get(position.pk, 0))}
                         for position in co.positions.all()]
            data.append({
                'id':       co.id,
                'archived_at': co.archived_at,
                'name':     co.name,
                'management_program_id': co.management_program_id,
                **image_fields(co),
                'address':  co.address,
                'lat':      co.location_lat,
                'lng':      co.location_lng,
                'positions': positions,
            })

        return Response(data)

    # POST — add company
    data = company_fields(company_data(request), partial=True)
    name    = data.get('name', '').strip()
    address = data.get('address')
    lat     = data.get('lat')
    lng     = data.get('lng')

    if not name:
        return Response({'error': 'name is required'}, status=400)

    from .program_scope import active_program
    management_program = active_program(request.user, data['management_program_id']) if data.get('management_program_id') is not None else None
    company = Company(
        name=name,
        management_program=management_program,
        address=address,
        location_lat=lat,
        location_lng=lng,
        added_by=request.user,
    )
    with CompanyImageChange(request, data) as image_change:
        with transaction.atomic():
            if management_program:
                company.management_program = active_program(request.user, management_program.id, lock=True)
            image_change.save(company)
    return Response({'id': company.id, 'name': company.name, 'management_program_id': company.management_program_id, **image_fields(company)}, status=201)


# ── PATCH + DELETE  /api/admin/companies/{id}/ ────────────────────────────────
# Replace the existing admin_company_detail function (was DELETE-only)
@api_view(['PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
@notify_changes('catalog')
@placement_catalog_lock
def admin_company_detail(request, company_id):
    if request.user.role != 'admin':
        return Response({'error': 'Admins only'}, status=403)
    if request.method == 'DELETE':
        try:
            with transaction.atomic():
                company = Company.objects.select_for_update().get(id=company_id)
                if Recommendation.objects.filter(position__company=company).exists():
                    return Response({'error': 'Archive this partner to preserve its recommendation and placement records.'}, status=409)
                old_key = company.image_key
                # Unapproved system suggestions are replaceable, not history.
                OJTPlacement.objects.filter(company=company, is_active_suggestion=True).delete()
                company.delete()
                transaction.on_commit(lambda: cleanup_image(old_key), robust=True)
        except Company.DoesNotExist:
            return Response({'error': 'Partner not found'}, status=404)
        except ProtectedError:
            return Response({
                'error': 'Partner cannot be deleted while placement history references it.',
            }, status=409)
        return Response(status=204)

    # ── PATCH ─────────────────────────────────────────────────────────────────
    data = company_fields(company_data(request), partial=True)
    with CompanyImageChange(request, data) as image_change:
        with transaction.atomic():
            try:
                company = Company.objects.select_for_update().get(id=company_id)
            except Company.DoesNotExist:
                return Response({'error': 'Partner not found'}, status=404)
            if company.archived_at:
                return Response({'error': 'Restore this partner before editing it.'}, status=409)
            if data.get('name', '').strip(): company.name = data['name'].strip()
            if 'address' in data: company.address = data['address']
            if 'lat' in data: company.location_lat = data['lat']
            if 'lng' in data: company.location_lng = data['lng']
            image_change.save(company)

    return Response({
        'id':      company.id,
        'name':    company.name,
        'address': company.address,
        'lat':     company.location_lat,
        'lng':     company.location_lng,
        **image_fields(company),
    })


# ── POST /api/admin/companies/{id}/positions/ ─────────────────────
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('catalog')
@placement_catalog_lock
def admin_company_positions(request, company_id):
    if request.user.role != 'admin':
        return Response({'error': 'Admins only'}, status=403)
    values = position_data(request.data)
    with transaction.atomic():
        try:
            company = Company.objects.select_for_update().get(id=company_id)
        except Company.DoesNotExist:
            return Response({'error': 'Partner not found'}, status=404)
        if company.archived_at:
            return Response({'error': 'Restore this partner before adding a position.'}, status=409)
        program_ids, requirements = position_scope(request.data)
        position = Position.objects.create(company=company, eligibility_configured_at=timezone.now(), **values)
        position.eligible_programs.set(program_ids)
        for category, percentage in requirements:
            PositionRequirement.objects.create(position=position, skill_category=category, required_percentage=percentage)

    return Response(catalog_position_payload(position), status=201)


# ── POST /api/admin/rerun-recommendations/ ────────────────────────
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('recommendations')
def admin_rerun_recommendations(request):
    """
    Manually re-run recommendation scoring for ALL students who have
    already submitted an assessment. Useful after bulk company/position
    changes or if scores look stale.
    """
    if request.user.role != 'admin':
        return Response({'error': 'Admins only'}, status=403)
    scope = request.data
    if not isinstance(scope, dict) or set(scope) - {'institute_id', 'program_id', 'batch_id'} or any(
            type(value) is not int or not 0 < value < 10**18 for value in scope.values()):
        return Response({'error': 'Choose valid institute, program or batch IDs.'}, status=400)
    batches = managed_batches(request.user).filter(status='active')
    for field, value in scope.items():
        batches = batches.filter(**{('id' if field == 'batch_id' else field): value})
    if scope:
        request._rerun_batch_ids = list(batches.values_list('id', flat=True))
        if not request._rerun_batch_ids:
            return Response({'error': 'No active batches in this scope.'}, status=404)
        batches = batches.filter(pk__in=request._rerun_batch_ids)

    try:
        count = 0
        errors = 0
        for enrollment in BatchEnrollment.objects.filter(batch__in=batches).select_related('student', 'batch'):
            try:
                _, progress, _ = recalculate_combined(enrollment.student, enrollment.batch)
                if progress['all_required_completed']:
                    count += 1
            except Exception:
                errors += 1

        return Response({
            'ok': True,
            'students_processed': count,
            'errors': errors,
            'active_model': RecommendationConfiguration.current_model(),
            'message': f'Recommendations re-run for {count} student(s).',
        })
    except Exception:
        return Response({'error': 'Recommendation refresh could not be completed. Please try again.'}, status=500)


# ── PATCH + DELETE  /api/admin/positions/{id}/ ───────────────────────────────
# Replace the existing admin_position_detail function (was DELETE-only)
@api_view(['PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
@notify_changes('catalog')
@placement_catalog_lock
def admin_position_detail(request, position_id):
    if request.user.role != 'admin':
        return Response({'error': 'Admins only'}, status=403)
    values = position_data(request.data, partial=True) if request.method == 'PATCH' else {}
    try:
        with transaction.atomic():
            position = Position.objects.select_for_update().get(id=position_id)
            if request.method == 'DELETE':
                if Recommendation.objects.filter(position=position).exists():
                    return Response({'error': 'Archive this position to preserve its recommendation and placement records.'}, status=409)
                OJTPlacement.objects.filter(position=position, is_active_suggestion=True).delete()
                position.delete()
                return Response(status=204)
            if not catalog_available(position):
                return Response({'error': 'Restore the partner and position before editing this opening.'}, status=409)
            if 'slots_available' in values:
                approved_count = allocated_approvals(position=position).count()
                if values['slots_available'] < approved_count:
                    return Response({'error': 'slots cannot be lower than the approved placement count.',
                                     'approved_count': approved_count}, status=409)
            program_ids, requirements = position_scope(request.data, position)
            changes_eligibility = 'eligible_program_ids' in request.data
            if changes_eligibility and position.eligibility_configured_at is None:
                position.eligibility_configured_at = timezone.now()
            for field, value in values.items():
                setattr(position, field, value)
            position.save()
            if changes_eligibility:
                position.eligible_programs.set(program_ids)
            changes_requirements = 'requirements' in request.data or 'category_requirements' in request.data
            if changes_requirements:
                position.requirements.all().delete()
                for category, percentage in requirements:
                    PositionRequirement.objects.create(position=position, skill_category=category, required_percentage=percentage)
            if changes_eligibility or changes_requirements:
                current = Recommendation.objects.filter(position=position, is_current=True)
                current.exclude(pk__in=eligible_recommendations(current).values('pk')).update(is_current=False)
    except Position.DoesNotExist:
        return Response({'error': 'Position not found'}, status=404)
    except ProtectedError:
        return Response({'error': 'Position cannot be deleted while placement history references it.'}, status=409)
    return Response(catalog_position_payload(position))


# ── GET/POST /api/admin/skills/ ───────────────────────────────────────────
def _skill_data(data, *, allow_blank_description=False):
    if not isinstance(data, dict):
        invalid('name', 'Skill details must be an object.')
    name = _question_category_name(data.get('name', ''))
    if not name:
        invalid('name', 'Name is required.')
    description = data.get('description', '')
    if not isinstance(description, str):
        invalid('description', 'Description must be text.')
    description = description.strip()
    if not description and not allow_blank_description:
        invalid('description', 'Enter a description for this skill.')
    if len(description) > 2000:
        invalid('description', 'Use at most 2000 characters for the description.')
    return name, description, tags_value(data.get('tags'))


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@notify_changes('taxonomy')
def admin_skills(request):
    if request.user.role != 'admin':
        return Response({'error': 'Forbidden'}, status=403)

    if request.method == 'GET':
        cats = SkillCategory.objects.filter(framework__isnull=True).all().order_by('name')
        return Response([{
            'id': c.id, 'name': c.name, 'description': c.description, 'tags': c.tags or []
        } for c in cats])

    elif request.method == 'POST':
        name, description, tags = _skill_data(request.data)

        cat, created = SkillCategory.objects.filter(framework__isnull=True).get_or_create(
            name__iexact=name,
            defaults={'name': name, 'description': description, 'tags': tags, 'created_by': request.user}
        )
        if not created:
            return Response({'error': 'Skill category already exists'}, status=400)

        return Response({
            'id': cat.id, 'name': cat.name, 'description': cat.description, 'tags': cat.tags or []
        }, status=201)

# ── PUT/DELETE /api/admin/skills/<id>/ ────────────────────────────────────
@api_view(['PUT', 'DELETE'])
@permission_classes([IsAuthenticated])
@notify_changes('taxonomy')
def admin_skill_detail(request, skill_id):
    if request.user.role != 'admin':
        return Response({'error': 'Forbidden'}, status=403)

    try:
        cat = SkillCategory.objects.filter(framework__isnull=True).get(id=skill_id)
    except SkillCategory.DoesNotExist:
        return Response({'error': 'Skill not found'}, status=404)

    if request.method == 'PUT':
        name, description, tags = _skill_data(request.data)

        if SkillCategory.objects.filter(framework__isnull=True).filter(name__iexact=name).exclude(id=skill_id).exists():
            return Response({'error': 'Another skill with this name already exists'}, status=400)

        cat.name = name
        cat.description = description
        cat.tags = tags
        cat.save(update_fields=['name', 'description', 'tags'])
        return Response({
            'id': cat.id, 'name': cat.name, 'description': cat.description, 'tags': cat.tags or []
        })

    elif request.method == 'DELETE':
        if (Question.objects.filter(skill_category=cat).exists() or
                PositionRequirement.objects.filter(skill_category=cat).exists() or
                SkillScore.objects.filter(skill_category=cat).exists() or
                CombinedCategoryScore.objects.filter(skill_category=cat).exists()):
            return Response({'error': 'This category is used by questions, requirements or score history and cannot be deleted.'}, status=409)
        cat.delete()
        return Response(status=204)



# ── GET /api/admin/reports/ ───────────────────────────────────────────────
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_reports(request):
    if request.user.role != 'admin':
        return Response({'error': 'Forbidden'}, status=403)

    from django.db.models import Count, Avg

    # --- Submission stats (all required included assessments in the active batch) ---
    total_students      = User.objects.filter(role='student', is_active=True).count()
    submitted_students = sum(
        1 for student in User.objects.filter(role='student', is_active=True)
        if (enrollment := current_enrollment(student)) and required_progress(student, enrollment.batch)['all_required_completed']
        and required_progress(student, enrollment.batch)['total_required_count']
    )
    pending_students    = total_students - submitted_students

    # --- Recommendation stats ---
    current_recs = current_recommendations()
    total_recs = current_recs.count()
    strong_matches = current_recs.filter(match_score__gte=80).count()
    fair_matches   = current_recs.filter(match_score__gte=60, match_score__lt=80).count()
    low_matches    = current_recs.filter(match_score__lt=60).count()

    # --- Average match score ---
    avg_score_data = current_recs.aggregate(avg=Avg('match_score'))
    avg_score = round(avg_score_data['avg'] or 0, 1)

    # Final batch category totals only; stopped/partial assessment scores stay
    # available in assessment detail but do not enter the competency report.
    catalogs = {}
    unlocked_pairs = {
        (profile.student_id, profile.batch_id)
        for profile in CombinedCompetencyProfile.objects.filter(is_finalized=True).select_related('student', 'batch')
        if combined_is_unlocked(profile.student, profile.batch, profile=profile, catalog=cached_catalog_fingerprint(profile.batch, catalogs))
    }
    category_groups = {}
    for score in CombinedCategoryScore.objects.select_related('skill_category__framework__program'):
        if (score.student_id, score.batch_id) not in unlocked_pairs:
            continue
        category = score.skill_category
        framework = category.framework
        key = category.pk if framework else category.name
        label = f'{category.name} · {framework.program.name} (v{framework.version})' if framework else category.name
        group = category_groups.setdefault(key, {'label': label, 'sum': 0.0, 'count': 0, 'students': set()})
        group['sum'] += score.percentage
        group['count'] += 1
        group['students'].add(score.student_id)
    skill_breakdown = sorted(({
        'category': group['label'],
        'avg_score': round(group['sum'] / group['count'], 1),
        'student_count': len(group['students']),
    } for group in category_groups.values()), key=lambda item: -item['avg_score'])

    # --- Top matched companies ---
    from django.db.models import Count as DCount, Avg as DAvg
    top_companies = (
        current_recs
        .filter(match_score__gte=60)
        .values('position__company__name')
        .annotate(match_count=DCount('id'), avg_score=DAvg('match_score'))
        .order_by('-match_count')[:5]
    )
    top_companies_out = [
        {
            'company': t['position__company__name'],
            'match_count': t['match_count'],
            'avg_score': round(t['avg_score'], 1),
        }
        for t in top_companies
    ]

    # --- Assessment completion rate per batch ---
    batches = Batch.objects.prefetch_related('enrollments').order_by('-created_at')[:10]
    batch_completion = []
    for b in batches:
        total = b.enrollments.count()
        if total == 0:
            continue
        submitted = sum(
            1 for enrollment in b.enrollments.select_related('student').all()
            if (progress := required_progress(enrollment.student, b))['total_required_count']
            and progress['all_required_completed']
        )
        batch_completion.append({
            'batch': b.name,
            'total': total,
            'submitted': submitted,
            'rate': round((submitted / total) * 100, 1) if total else 0,
        })

    return Response({
        'submission_stats': {
            'total': total_students,
            'submitted': submitted_students,
            'pending': pending_students,
        },
        'recommendation_stats': {
            'total': total_recs,
            'strong': strong_matches,
            'fair': fair_matches,
            'low': low_matches,
            'avg_score': avg_score,
            'metric': 'legacy-hybrid-reference',
            'not_current_order': True,
        },
        'skill_breakdown': skill_breakdown,
        'top_companies': top_companies_out,
        'assessment_recommendation_stats': {
            label: sum(assessment_band(row) == label for row in current_recs)
            for label in ('Minimums met', 'Below minimums', 'Unassessed requirements')
        },
        'batch_completion': batch_completion,
    })


# ══════════════════════════════════════════════════════════════════════════
# OJT PLACEMENTS
# ═══════════════════════════════════════════════════════════════════════════

def _placement_batch(student_id, instructor=None):
    """Use the student's newest active enrollment, then newest enrollment."""
    enrollments = BatchEnrollment.objects.filter(student_id=student_id).select_related('batch')
    if instructor is not None:
        enrollments = enrollments.filter(batch__in=managed_batches(instructor))
    enrollment = enrollments.filter(batch__status='active').order_by('-enrolled_at', '-id').first()
    if enrollment is None:
        enrollment = enrollments.order_by('-enrolled_at', '-id').first()
    return enrollment.batch if enrollment else None


def _serialize_placement(placement):
    return {
        'recommendation_evidence': placement_evidence(placement),
        'id': placement.id,
        'student': {
            'id': placement.student_id,
            'name': placement.student.name,
            'school_id': placement.student.school_id,
            'email': placement.student.email,
            'course': placement.student.course,
            'photo_url': placement.student.photo_url,
        },
        'company': {
            'id': placement.company_id,
            'name': placement.company.name,
            **image_fields(placement.company),
            'address': placement.company.address or {},
        },
        'position': {
            'id': placement.position_id,
            'title': placement.position.title,
        },
        'recommendation_id': placement.recommendation_id,
        'batch': (
            {'id': placement.batch_id, 'name': placement.batch.name,
             'program_id': placement.batch.program_id, 'institute_id': placement.batch.institute_id}
            if placement.batch_id else None
        ),
        'match_score_at_assignment': placement.match_score_at_assignment,
        'category_score_component_at_assignment': placement.category_score_component_at_assignment,
        'nlp_score_component_at_assignment': placement.nlp_score_component_at_assignment,
        'location_score_component_at_assignment': placement.location_score_component_at_assignment,
        'distance_km_at_assignment': placement.distance_km_at_assignment,
        'status': placement.status,
        'remarks': placement.remarks,
        'assigned_by': (
            {'id': placement.assigned_by_id, 'name': placement.assigned_by.name}
            if placement.assigned_by_id else None
        ),
        'approved_by': (
            {'id': placement.approved_by_id, 'name': placement.approved_by.name}
            if placement.approved_by_id else None
        ),
        'removed_by': (
            {'id': placement.removed_by_id, 'name': placement.removed_by.name}
            if placement.removed_by_id else None
        ),
        'rejected_by': (
            {'id': placement.rejected_by_id, 'name': placement.rejected_by.name}
            if placement.rejected_by_id else None
        ),
        'created_at': placement.created_at,
        'updated_at': placement.updated_at,
        'approved_at': placement.approved_at,
        'removed_at': placement.removed_at,
        'rejected_at': placement.rejected_at,
        'completed_at': placement.completed_at,
        'legacy_record': placement.status == 'completed',
    }


def _serialize_placement_visibility(placement, include_unplaced=False):
    """Small, read-only placement payload for student and instructor screens."""
    if placement is None:
        if not include_unplaced:
            return None
        return {
            'id': None,
            'status': 'unplaced',
            'company': None,
            'position': None,
            'match_score_at_assignment': None,
            'approved_at': None,
        }

    return {
        'id': placement.id,
        'status': placement.status,
        'completed_at': placement.completed_at,
        'company': {
            'id': placement.company_id,
            'name': placement.company.name,
            **image_fields(placement.company),
            'address': placement.company.address or {},
            'address_text': _company_address_text(placement.company.address),
        },
        'position': {
            'id': placement.position_id,
            'title': placement.position.title,
        },
        'match_score_at_assignment': placement.match_score_at_assignment,
        'recommendation_evidence': placement_evidence(placement),
        'approved_at': placement.approved_at,
        'updated_at': placement.updated_at,
    }


def _approved_student_placement(student_id):
    return _placement_select_related(allocated_approvals(student_id=student_id)).order_by('-approved_at', '-id').first()


def _visible_placements_by_student(student_ids, batch=None):
    """Approved placement wins; otherwise expose only the latest workflow state."""
    if not student_ids:
        return {}
    if batch is not None:
        rows = _placement_select_related(OJTPlacement.objects.filter(student_id__in=student_ids,
            batch=batch, is_active_suggestion=False)).order_by('-updated_at', '-id')
        result = {}
        for row in attach_placement_evidence(rows):
            priority = {'approved': 2}
            if row.student_id not in result or priority.get(row.status, 0) > priority.get(result[row.student_id].status, 0):
                result[row.student_id] = row
        return result

    latest = {}
    current_batches = {}
    for sid, bid in BatchEnrollment.objects.filter(student_id__in=student_ids, batch__status='active').order_by('-enrolled_at', '-id').values_list('student_id', 'batch_id'):
        current_batches.setdefault(sid, bid)
    placements = _placement_select_related(
        OJTPlacement.objects.filter(student_id__in=student_ids, is_active_suggestion=False)
    ).order_by('student_id', '-updated_at', '-id')
    for placement in attach_placement_evidence(placements):
        if placement.batch_id is None or placement.batch_id == current_batches.get(placement.student_id):
            latest.setdefault(placement.student_id, placement)

    approved = {}
    approved_rows = _placement_select_related(
        allocated_approvals(student_id__in=student_ids)
    ).order_by('student_id', '-approved_at', '-id')
    for placement in attach_placement_evidence(approved_rows):
        approved.setdefault(placement.student_id, placement)

    return {
        student_id: approved.get(student_id) or latest.get(student_id)
        for student_id in student_ids
    }


def _placement_area(address):
    """Group by city first, province second, with a stable empty fallback."""
    if not isinstance(address, dict):
        return 'Unknown Area'
    for key in ('city', 'province'):
        value = address.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return 'Unknown Area'


def _placement_select_related(queryset):
    return queryset.select_related(
        'student', 'company', 'position', 'recommendation', 'batch',
        'assigned_by', 'approved_by', 'removed_by', 'rejected_by',
    )


def _positive_int(raw_value, field_name):
    if raw_value in (None, ''):
        return None, None
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        return None, f'{field_name} must be an integer.'
    if value <= 0:
        return None, f'{field_name} must be greater than zero.'
    return value, None


def _query_flag(request, name):
    return str(request.query_params.get(name, '')).lower() in ('1', 'true', 'yes')


def _can_manage_placement_student(user, student_id):
    if user.role == 'admin':
        return True
    return user.role == 'instructor' and BatchEnrollment.objects.filter(
        student_id=student_id, batch__in=managed_batches(user),
    ).exists()


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def placement_suggestions(request):
    """Recommendation-ranked students grouped under company positions."""
    if request.user.role not in ('admin', 'instructor'):
        return Response({'error': 'Forbidden'}, status=403)

    company_id, error = _positive_int(request.query_params.get('company_id'), 'company_id')
    if error:
        return Response({'error': error}, status=400)
    position_id, error = _positive_int(request.query_params.get('position_id'), 'position_id')
    if error:
        return Response({'error': error}, status=400)
    batch_id, error = _positive_int(request.query_params.get('batch_id'), 'batch_id')
    if error:
        return Response({'error': error}, status=400)

    include_history = _query_flag(request, 'include_history')
    include_placed = _query_flag(request, 'include_placed')

    enrollments = BatchEnrollment.objects.all()
    if request.user.role == 'instructor':
        enrollments = enrollments.filter(batch__in=managed_batches(request.user))
    if batch_id:
        enrollments = enrollments.filter(batch_id=batch_id)
    student_ids = list(enrollments.values_list('student_id', flat=True).distinct())
    if request.user.role == 'admin' and not batch_id:
        student_ids = list(
            User.objects.filter(role='student', is_active=True).values_list('id', flat=True)
        )

    scoped_enrollments = BatchEnrollment.objects.filter(student_id__in=student_ids).select_related('batch')
    if request.user.role == 'instructor':
        scoped_enrollments = scoped_enrollments.filter(batch__in=managed_batches(request.user))
    batch_by_student = {}
    for enrollment in scoped_enrollments.filter(batch__status='active').order_by(
        'student_id', '-enrolled_at', '-id',
    ):
        batch_by_student.setdefault(enrollment.student_id, enrollment.batch)
    for enrollment in scoped_enrollments.order_by('student_id', '-enrolled_at', '-id'):
        batch_by_student.setdefault(enrollment.student_id, enrollment.batch)
    catalogs = {}
    unlocked_pairs = {
        (student_id, batch.id) for student_id, batch in batch_by_student.items()
        if combined_is_unlocked(User.objects.get(id=student_id), batch, catalog=cached_catalog_fingerprint(batch, catalogs))
    }

    companies = Company.objects.filter(archived_at__isnull=True).order_by('name', 'id')
    if company_id:
        companies = companies.filter(id=company_id)
    if position_id:
        companies = companies.filter(positions__id=position_id).distinct()

    positions_query = active_positions().filter(company__in=companies)
    if request.user.role == 'instructor':
        active_batches = managed_batches(request.user).filter(status='active')
        if batch_id:
            active_batches = active_batches.filter(pk=batch_id)
        positions_query = for_programs(positions_query, active_batches.values_list('program_id', flat=True))
    if position_id:
        positions_query = positions_query.filter(id=position_id)
    position_ids = list(positions_query.values_list('id', flat=True))

    recommendations = (
        eligible_recommendations(Recommendation.objects.filter(
            student_id__in=student_ids, position_id__in=position_ids, is_current=True))
        .select_related('student', 'position')
        .order_by(*candidate_order_fields())
    )
    recommendations_by_position = {}
    for recommendation in recommendations:
        if (recommendation.student_id, recommendation.batch_id) in unlocked_pairs:
            recommendations_by_position.setdefault(recommendation.position_id, []).append(recommendation)

    approved_counts = {
        row['position_id']: row['count']
        for row in allocated_approvals(position_id__in=position_ids).values('position_id').annotate(count=Count('id'))
    }
    scoped_approvals = allocated_approvals(student_id__in=student_ids)
    if request.user.role == 'instructor':
        scoped_approvals = scoped_approvals.filter(batch__in=managed_batches(request.user))
    approved_by_student = {
        placement.student_id: placement
        for placement in _placement_select_related(scoped_approvals)
    }
    latest_by_student_position = {}
    for placement in _placement_select_related(OJTPlacement.objects.filter(
        student_id__in=student_ids, position_id__in=position_ids,
    )).order_by('student_id', 'position_id', '-updated_at', '-id'):
        latest_by_student_position.setdefault(
            (placement.student_id, placement.batch_id, placement.position_id), placement,
        )

    output = []
    for company in companies:
        positions_output = []
        positions = company.positions.filter(pk__in=position_ids).prefetch_related('eligible_programs__institute').order_by('title', 'id')
        for position in positions:
            students = []
            for recommendation in recommendations_by_position.get(position.id, []):
                approved = approved_by_student.get(recommendation.student_id)
                latest = latest_by_student_position.get(
                    (recommendation.student_id, recommendation.batch_id, position.id),
                )
                if approved is not None:
                    suggestion_status = (
                        OJTPlacement.STATUS_APPROVED
                        if approved.position_id == position.id else 'already_placed'
                    )
                    status_placement = approved
                elif latest is not None:
                    suggestion_status = latest.status
                    status_placement = latest
                else:
                    suggestion_status = 'unplaced'
                    status_placement = None

                if suggestion_status in (
                    OJTPlacement.STATUS_REMOVED, OJTPlacement.STATUS_REJECTED,
                ) and not include_history:
                    continue
                if suggestion_status == 'already_placed' and not include_placed:
                    continue

                batch = batch_by_student.get(recommendation.student_id)
                students.append({**api_fields(recommendation),
                    'recommendation_id': recommendation.id,
                    'placement_id': status_placement.id if status_placement else None,
                    'placement_status': suggestion_status,
                    'student': {
                        'id': recommendation.student_id,
                        'name': recommendation.student.name,
                        'school_id': recommendation.student.school_id,
                        'course': recommendation.student.course,
                        'photo_url': recommendation.student.photo_url,
                    },
                    'batch': {'id': batch.id, 'name': batch.name, 'program_id': batch.program_id,
                              'institute_id': batch.institute_id} if batch else None,
                    'match_score': recommendation.match_score,
                    'category_score_component': recommendation.category_score_component,
                    'nlp_score_component': recommendation.nlp_score_component,
                    'location_score_component': recommendation.location_score_component,
                    'distance_km': recommendation.distance_km,
                    'approved_placement': (
                        {
                            'id': approved.id,
                            'company_id': approved.company_id,
                            'company_name': approved.company.name,
                            **image_fields(approved.company, 'company_'),
                            'position_id': approved.position_id,
                            'position_title': approved.position.title,
                        }
                        if approved else None
                    ),
                })

            approved_count = approved_counts.get(position.id, 0)
            positions_output.append({
                'id': position.id,
                'title': position.title,
                'slots_available': position.slots_available,
                'approved_count': approved_count,
                'remaining_slots': max(position.slots_available - approved_count, 0),
                **position_scope_payload(position),
                'suggested_students': students,
            })
        if not positions_output:
            continue
        output.append({
            'id': company.id,
            'name': company.name,
            **image_fields(company),
            'address': company.address or {},
            'lat': company.location_lat,
            'lng': company.location_lng,
            'positions': positions_output,
        })

    eligible_students = []
    for student in User.objects.filter(id__in=student_ids, role='student', is_active=True).order_by('name'):
        batch = batch_by_student.get(student.id)
        eligible_students.append({
            'id': student.id,
            'name': student.name,
            'student_id': student.school_id,
            'course': student.course,
            'photo_url': student.photo_url,
            'batch': {'id': batch.id, 'name': batch.name, 'program_id': batch.program_id, 'institute_id': batch.institute_id,
                      'status': batch.status} if batch else None,
        })

    current_approvals = _placement_select_related(allocated_approvals())
    if request.user.role == 'instructor':
        current_approvals = current_approvals.filter(batch__in=managed_batches(request.user))
    if batch_id:
        current_approvals = current_approvals.filter(batch_id=batch_id)
    return Response({
        'companies': output,
        'eligible_students': eligible_students,
        'approved_placements': [_serialize_placement(item) for item in current_approvals],
        'include_history': include_history,
        'include_placed': include_placed,
    })


def _manual_approval(request, student, batch, position):
    """Save the current evidence, if any, after scope and capacity validation."""
    recommendation = (eligible_recommendations(Recommendation.objects.filter(
        student=student, batch=batch, position=position, is_current=True,
    )).first() if combined_is_unlocked(student, batch) else None)
    placement = OJTPlacement(
        student=student,
        company=position.company,
        position=position,
        batch=batch,
        status=OJTPlacement.STATUS_APPROVED,
        remarks=str(request.data.get('remarks') or '').strip(),
        assigned_by=request.user,
        approved_by=request.user,
        approved_at=timezone.now(),
    )
    if recommendation:
        placement.copy_recommendation_snapshot(recommendation)
    placement.clean()
    placement.save()
    return placement


def _record_placement_decision(actor, placement, action, description, *, notify):
    from .notifications import notify_users, wake_recipients

    activity = record_action(actor, action, 'student', placement.student_id, placement.batch_id,
                             activity_description=description, placement_id=placement.pk)
    wake_recipients([actor.pk, placement.student_id], ('activity',))
    if notify:
        notify_users([placement.student_id], source_key=f'placement:{activity.pk}', kind='placement',
                     title=description, destination='/student/results', batch_id=placement.batch_id,
                     activity=activity)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('placement')
@placement_write_lock
def placement_approve(request):
    if request.user.role not in ('admin', 'instructor'):
        return Response({'error': 'Forbidden'}, status=403)
    recommendation_id, error = _positive_int(
        request.data.get('recommendation_id'), 'recommendation_id',
    )
    if error or recommendation_id is None:
        return Response({'error': error or 'recommendation_id is required.'}, status=400)

    try:
        with transaction.atomic():
            recommendation = Recommendation.objects.select_for_update().get(id=recommendation_id)
            if not _can_manage_placement_student(request.user, recommendation.student_id):
                return Response({'error': 'Student is not enrolled in one of your batches.'}, status=403)
            if request.user.role == 'instructor' and (
                recommendation.batch_id is None or not managed_batches(request.user).filter(pk=recommendation.batch_id).exists()
            ):
                return Response({'error': 'Recommendation is outside your batches.'}, status=403)
            student = User.objects.select_for_update().get(id=recommendation.student_id)
            position = Position.objects.select_for_update().select_related('company').get(
                id=recommendation.position_id,
            )
            if not catalog_available(position):
                return Response({'error': 'This partner or position is archived. Choose an available opening.'}, status=409)

            current = _placement_select_related(allocated_approvals(student=student)).first()
            if current:
                if request.user.role == 'instructor' and (current.batch_id is None or not managed_batches(request.user).filter(pk=current.batch_id).exists()):
                    return Response({'error': 'Student already has an approved placement.'}, status=409)
                if current.position_id == position.id:
                    return Response({'placement': _serialize_placement(current), 'idempotent': True})
                return Response({
                    'error': 'Student already has an approved placement.',
                    'placement': _serialize_placement(current),
                }, status=409)

            if not student.is_active:
                return Response({'error': 'Restore the student account before assigning a placement.'}, status=409)

            if not recommendation.batch_id or not recommendation.is_current or not combined_is_unlocked(
                recommendation.student, recommendation.batch,
            ):
                return Response({'error': 'Final recommendations are locked for this student.'}, status=409)
            if not eligible_recommendations(Recommendation.objects.filter(pk=recommendation.pk)).exists():
                return Response({'error': 'This opening is unavailable for the student’s program and framework.'}, status=409)

            approved_count = allocated_approvals(position=position).count()
            if approved_count >= position.slots_available:
                return Response({
                    'error': 'No remaining slots for this position.',
                    'slots_available': position.slots_available,
                    'approved_count': approved_count,
                    'remaining_slots': 0,
                }, status=409)

            placement = OJTPlacement.objects.select_for_update().filter(
                recommendation=recommendation,
                status=OJTPlacement.STATUS_SUGGESTED,
            ).order_by('-id').first()
            if placement and request.user.role == 'instructor' and (
                placement.batch_id is None or not managed_batches(request.user).filter(pk=placement.batch_id).exists()
            ):
                return Response({'error': 'Placement is outside your batches.'}, status=403)
            created = placement is None
            if placement is None:
                placement = OJTPlacement(
                    student=student,
                    company=position.company,
                    position=position,
                    batch=recommendation.batch,
                )
            placement.copy_recommendation_snapshot(recommendation)
            placement.batch = recommendation.batch
            placement.status = OJTPlacement.STATUS_APPROVED
            placement.is_active_suggestion = False
            placement.assigned_by = placement.assigned_by or request.user
            placement.approved_by = request.user
            placement.approved_at = timezone.now()
            if 'remarks' in request.data:
                placement.remarks = str(request.data.get('remarks') or '').strip()
            placement.clean()
            placement.save()
            _record_placement_decision(request.user, placement, 'placement.approve', 'OJT placement approved', notify=True)
    except Recommendation.DoesNotExist:
        return Response({'error': 'Recommendation not found.'}, status=404)
    except IntegrityError:
        return Response({'error': 'Student already has an approved placement.'}, status=409)

    return Response(
        {'placement': _serialize_placement(placement)},
        status=201 if created else 200,
    )


def _change_placement_status(request, new_status):
    if request.user.role not in ('admin', 'instructor'):
        return Response({'error': 'Forbidden'}, status=403)
    remarks = str(request.data.get('remarks') or '').strip()
    if not remarks:
        return Response({'error': 'remarks is required.'}, status=400)
    placement_id, placement_error = _positive_int(
        request.data.get('placement_id'), 'placement_id',
    )
    recommendation_id, recommendation_error = _positive_int(
        request.data.get('recommendation_id'), 'recommendation_id',
    )
    if placement_error:
        return Response({'error': placement_error}, status=400)
    if recommendation_error:
        return Response({'error': recommendation_error}, status=400)
    if placement_id is None and recommendation_id is None:
        return Response({
            'error': 'placement_id or recommendation_id is required.',
        }, status=400)

    try:
        with transaction.atomic():
            recommendation = None
            if placement_id:
                initial = OJTPlacement.objects.get(id=placement_id)
                if request.user.role == 'instructor' and (initial.batch_id is None or not managed_batches(request.user).filter(pk=initial.batch_id).exists()):
                    return Response({'error': 'Placement is outside your batches.'}, status=403)
                if not _can_manage_placement_student(request.user, initial.student_id):
                    return Response({'error': 'Student is not enrolled in one of your batches.'}, status=403)
                User.objects.select_for_update().get(id=initial.student_id)
                Position.objects.select_for_update().get(id=initial.position_id)
                placement = _placement_select_related(
                    # Related audit users are nullable. PostgreSQL cannot apply
                    # FOR UPDATE to the nullable side of those outer joins, so
                    # lock only the placement row while still eager-loading it.
                    OJTPlacement.objects.select_for_update(of=('self',)),
                ).get(id=placement_id)
            else:
                recommendation = Recommendation.objects.select_for_update().select_related(
                    'student', 'position__company',
                ).get(id=recommendation_id)
                if not _can_manage_placement_student(request.user, recommendation.student_id):
                    return Response({'error': 'Student is not enrolled in one of your batches.'}, status=403)
                if request.user.role == 'instructor' and (
                    recommendation.batch_id is None or not managed_batches(request.user).filter(pk=recommendation.batch_id).exists()
                ):
                    return Response({'error': 'Recommendation is outside your batches.'}, status=403)
                User.objects.select_for_update().get(id=recommendation.student_id)
                Position.objects.select_for_update().get(id=recommendation.position_id)
                placement = _placement_select_related(
                    OJTPlacement.objects.select_for_update(of=('self',)).filter(
                        recommendation=recommendation,
                    ),
                ).order_by('-updated_at', '-id').first()

                if placement and request.user.role == 'instructor' and (
                    placement.batch_id is None or not managed_batches(request.user).filter(pk=placement.batch_id).exists()
                ):
                    return Response({'error': 'Placement is outside your batches.'}, status=403)

                if placement and placement.status in (
                    OJTPlacement.STATUS_REMOVED, OJTPlacement.STATUS_REJECTED,
                ):
                    if placement.status == new_status:
                        return Response({
                            'placement': _serialize_placement(placement),
                            'idempotent': True,
                        })
                    return Response({
                        'error': f'Suggestion is already {placement.status}.',
                        'placement': _serialize_placement(placement),
                    }, status=409)

                if placement is None:
                    placement = OJTPlacement(
                        student=recommendation.student,
                        company=recommendation.position.company,
                        position=recommendation.position,
                        batch=recommendation.batch,
                    )
                    placement.copy_recommendation_snapshot(recommendation)

            if placement.status == new_status:
                return Response({
                    'placement': _serialize_placement(placement), 'idempotent': True,
                })
            if placement.batch_id and (placement.batch.status != 'active' or not BatchEnrollment.objects.filter(
                    batch_id=placement.batch_id, student_id=placement.student_id).exists()):
                return Response({'error': 'This decision belongs to an archived batch or previous enrollment and is read-only.'}, status=409)
            if placement.status in (
                OJTPlacement.STATUS_REMOVED, OJTPlacement.STATUS_REJECTED, OJTPlacement.STATUS_LEGACY_COMPLETED,
            ):
                return Response({
                    'error': f'Placement is already {placement.status}.',
                    'placement': _serialize_placement(placement),
                }, status=409)

            previous_status = placement.status
            placement.status = new_status
            placement.is_active_suggestion = False
            placement.remarks = remarks
            now = timezone.now()
            if new_status == OJTPlacement.STATUS_REMOVED:
                placement.removed_by = request.user
                placement.removed_at = now
            else:
                placement.rejected_by = request.user
                placement.rejected_at = now
            placement.clean()
            placement.save()
            if new_status == OJTPlacement.STATUS_REJECTED:
                _record_placement_decision(request.user, placement, 'placement.reject', 'OJT suggestion reviewed', notify=False)
            else:
                _record_placement_decision(request.user, placement, 'placement.update', 'OJT placement changed',
                                           notify=previous_status == OJTPlacement.STATUS_APPROVED)
    except OJTPlacement.DoesNotExist:
        return Response({'error': 'Placement not found.'}, status=404)
    except Recommendation.DoesNotExist:
        return Response({'error': 'Recommendation not found.'}, status=404)

    return Response({'placement': _serialize_placement(placement)})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('placement')
@placement_write_lock
def placement_remove(request):
    return _change_placement_status(request, OJTPlacement.STATUS_REMOVED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('placement')
@placement_write_lock
def placement_reject(request):
    return _change_placement_status(request, OJTPlacement.STATUS_REJECTED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@notify_changes('placement')
@placement_write_lock
def placement_manual_assign(request):
    if request.user.role not in ('admin', 'instructor'):
        return Response({'error': 'Forbidden'}, status=403)
    student_id, error = _positive_int(request.data.get('student_id'), 'student_id')
    if error or student_id is None:
        return Response({'error': error or 'student_id is required.'}, status=400)
    position_id, error = _positive_int(request.data.get('position_id'), 'position_id')
    if error or position_id is None:
        return Response({'error': error or 'position_id is required.'}, status=400)
    batch_id, error = _positive_int(request.data.get('batch_id'), 'batch_id')
    if error:
        return Response({'error': error}, status=400)

    try:
        with transaction.atomic():
            student = User.objects.select_for_update().get(id=student_id, role='student')
            if not _can_manage_placement_student(request.user, student.id):
                return Response({'error': 'Student is not enrolled in one of your batches.'}, status=403)
            position = Position.objects.select_for_update().select_related('company').get(
                id=position_id,
            )
            if not catalog_available(position):
                return Response({'error': 'This partner or position is archived. Choose an available opening.'}, status=409)
            current = _placement_select_related(allocated_approvals(student=student)).first()
            if current:
                if request.user.role == 'instructor' and (current.batch_id is None or not managed_batches(request.user).filter(pk=current.batch_id).exists()):
                    return Response({'error': 'Student already has an approved placement.'}, status=409)
                return Response({
                    'error': 'Student already has an approved placement.',
                    'placement': _serialize_placement(current),
                }, status=409)

            if not student.is_active:
                return Response({'error': 'Restore the student account before assigning a placement.'}, status=409)

            approved_count = allocated_approvals(position=position).count()
            if approved_count >= position.slots_available:
                return Response({
                    'error': 'No remaining slots for this position.',
                    'slots_available': position.slots_available,
                    'approved_count': approved_count,
                    'remaining_slots': 0,
                }, status=409)

            if batch_id:
                enrollment = BatchEnrollment.objects.select_related('batch').filter(
                    batch_id=batch_id, student=student,
                ).first()
                if enrollment is None:
                    return Response({
                        'error': 'Student is not enrolled in the selected batch.',
                    }, status=400)
                if request.user.role == 'instructor' and not managed_batches(request.user).filter(pk=enrollment.batch_id).exists():
                    return Response({'error': 'Selected batch is outside your batches.'}, status=403)
                batch = enrollment.batch
            else:
                batch = _placement_batch(student.id, request.user if request.user.role == 'instructor' else None)

            if not batch or batch.status != 'active':
                return Response({'error': 'Choose an active enrolled batch for a new placement.'}, status=409)
            if not accepts_batch(position, batch):
                return Response({'error': 'This opening is unavailable for the student’s program.'}, status=409)
            if BatchEnrollment.objects.filter(student=student, batch=batch, profile_review_required=True).exists():
                return Response({'error': 'The student must confirm their profile for this batch first.'}, status=409)
            placement = _manual_approval(request, student, batch, position)
            _record_placement_decision(request.user, placement, 'placement.approve', 'OJT placement approved', notify=True)
    except User.DoesNotExist:
        return Response({'error': 'Student not found.'}, status=404)
    except Position.DoesNotExist:
        return Response({'error': 'Position not found.'}, status=404)
    except IntegrityError:
        return Response({'error': 'Student already has an approved placement.'}, status=409)

    return Response({'placement': _serialize_placement(placement)}, status=201)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def placement_history(request):
    if request.user.role not in ('admin', 'instructor'):
        return Response({'error': 'Forbidden'}, status=403)

    placements = _placement_select_related(OJTPlacement.objects.filter(is_active_suggestion=False))
    if request.user.role == 'instructor':
        placements = placements.filter(
            batch__in=managed_batches(request.user),
        ).distinct()

    status_filter = request.query_params.get('status')
    if status_filter:
        valid_statuses = {choice[0] for choice in OJTPlacement.STATUS_CHOICES}
        if status_filter not in valid_statuses:
            return Response({'error': 'Invalid status.'}, status=400)
        placements = placements.filter(status=status_filter)

    organization_filters = {}
    for query_name, field_name in (
        ('student_id', 'student_id'),
        ('company_id', 'company_id'),
        ('position_id', 'position_id'),
        ('batch_id', 'batch_id'),
        ('institute_id', 'batch__institute_id'),
        ('program_id', 'batch__program_id'),
    ):
        value, error = _positive_int(request.query_params.get(query_name), query_name)
        if error:
            return Response({'error': error}, status=400)
        if query_name in ('institute_id', 'program_id'):
            organization_filters[query_name] = value
        elif value:
            placements = placements.filter(**{field_name: value})

    placements = placements.filter(batch_visibility_q(**organization_filters, prefix='batch__'))

    search = str(request.query_params.get('q', '')).strip()
    if search:
        placements = placements.filter(
            Q(student__name__icontains=search) | Q(student__school_id__icontains=search) |
            Q(company__name__icontains=search) | Q(position__title__icontains=search) |
            Q(remarks__icontains=search) | Q(batch__name__icontains=search))
    try:
        limit = min(max(int(request.query_params.get('limit', 200)), 1), 500)
        offset = max(int(request.query_params.get('offset', 0)), 0)
    except (TypeError, ValueError):
        return Response({'error': 'limit and offset must be integers.'}, status=400)

    placements = placements.order_by('-updated_at', '-id')
    total = placements.count()
    page = placements[offset:offset + limit]
    return Response({
        'count': total,
        'limit': limit,
        'offset': offset,
        'placements': [_serialize_placement(placement) for placement in attach_placement_evidence(page)],
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def placement_analytics(request):
    """System-wide OJT capacity, placement, and area analytics for admins."""
    if request.user.role != 'admin':
        return Response({'error': 'Admins only'}, status=403)

    from collections import Counter

    students = list(
        User.objects.filter(role='student', is_active=True).only('id', 'address')
    )
    approved_placements = list(
        allocated_approvals()
        .select_related('company')
        .only('student_id', 'position_id', 'company__address')
    )
    approved_student_ids = {placement.student_id for placement in approved_placements}

    student_counts = Counter(_placement_area(student.address) for student in students)
    unplaced_counts = Counter(
        _placement_area(student.address)
        for student in students
        if student.id not in approved_student_ids
    )

    companies = list(Company.objects.filter(archived_at__isnull=True).only('id', 'address'))
    company_counts = Counter(_placement_area(company.address) for company in companies)
    placement_counts = Counter(
        _placement_area(placement.company.address)
        for placement in approved_placements
    )

    approved_by_position = Counter(
        placement.position_id for placement in approved_placements
    )
    total_slots = 0
    available_slots = 0
    total_slots_by_area = Counter()
    available_slots_by_area = Counter()
    for position in Position.objects.filter(archived_at__isnull=True, company__archived_at__isnull=True).select_related('company'):
        area = _placement_area(position.company.address)
        position_slots = position.slots_available or 0
        position_free = max(
            position_slots - approved_by_position.get(position.id, 0), 0,
        )
        total_slots += position_slots
        available_slots += position_free
        total_slots_by_area[area] += position_slots
        available_slots_by_area[area] += position_free

    all_areas = sorted(
        set(student_counts)
        | set(unplaced_counts)
        | set(company_counts)
        | set(placement_counts)
        | set(total_slots_by_area)
    )
    area_breakdown = [{
        'area': area,
        'student_count': student_counts.get(area, 0),
        'approved_placements': placement_counts.get(area, 0),
        'unplaced_students': unplaced_counts.get(area, 0),
        'company_count': company_counts.get(area, 0),
        'total_slots': total_slots_by_area.get(area, 0),
        'available_slots': available_slots_by_area.get(area, 0),
    } for area in all_areas]

    def top_areas(metric):
        return [
            {'area': row['area'], 'count': row[metric]}
            for row in sorted(
                (item for item in area_breakdown if item[metric] > 0),
                key=lambda item: (-item[metric], item['area'].lower()),
            )[:5]
        ]

    active_student_ids = {student.id for student in students}
    approved_count = len(approved_placements)
    unplaced_count = len(students) - len(
        approved_student_ids.intersection(active_student_ids)
    )
    fill_rate = round((approved_count / total_slots) * 100, 1) if total_slots else 0

    return Response({
        'summary': {
            'total_ojt_slots': total_slots,
            'approved_placements': approved_count,
            'remaining_slots': available_slots,
            'unplaced_students': unplaced_count,
            'placement_fill_rate': fill_rate,
        },
        'area_breakdown': area_breakdown,
        'top_areas': {
            'by_student_count': top_areas('student_count'),
            'by_placement_count': top_areas('approved_placements'),
        },
        'generated_at': timezone.now(),
    })


PLACEMENT_REPORT_TYPES = {
    'company_placements',
    'student_placements',
    'placement_history',
}


def _placement_report_queryset(user):
    placements = _placement_select_related(OJTPlacement.objects.filter(is_active_suggestion=False))
    if user.role == 'instructor':
        placements = placements.filter(
            batch__in=managed_batches(user),
        ).distinct()
    return placements


def _company_address_text(address):
    if not address:
        return ''
    if isinstance(address, str):
        return address
    keys = ('street', 'barangay', 'city', 'municipality', 'province', 'region')
    values = []
    for key in keys:
        value = address.get(key)
        if value and value not in values:
            values.append(str(value))
    if not values:
        for value in address.values():
            if isinstance(value, str) and value.strip() and value not in values:
                values.append(value)
    return ', '.join(values)


def _serialize_placement_report_record(placement, capacity_by_position):
    serialized = _serialize_placement(placement)
    capacity = capacity_by_position.get(placement.position_id, {})
    slots_available = placement.position.slots_available
    approved_count = capacity.get('approved_count', 0)
    serialized['company']['address_text'] = _company_address_text(
        placement.company.address,
    )
    serialized['position'].update({
        'slots_available': slots_available,
        'approved_count': approved_count,
        'remaining_slots': max(slots_available - approved_count, 0),
    })
    return serialized


@never_cache
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def placement_reports(request):
    """Filtered, export-ready placement records for frontend PDF/XLSX reports."""
    if request.user.role not in ('admin', 'instructor'):
        return Response({'error': 'Forbidden'}, status=403)

    report_type = request.query_params.get('report_type', 'company_placements')
    if report_type not in PLACEMENT_REPORT_TYPES:
        return Response({
            'error': 'Invalid report_type.',
            'supported_report_types': sorted(PLACEMENT_REPORT_TYPES),
        }, status=400)

    placements = _placement_report_queryset(request.user)
    status_filter = request.query_params.get('status', 'all').strip().lower()
    valid_statuses = {choice[0] for choice in OJTPlacement.STATUS_CHOICES}
    if status_filter not in valid_statuses | {'all'}:
        return Response({'error': 'Invalid status.'}, status=400)
    if status_filter != 'all':
        placements = placements.filter(status=status_filter)

    applied_filters = {
        'status': status_filter,
        'company_id': None,
        'position_id': None,
        'batch_id': None,
        'institute_id': None,
        'program_id': None,
        'course': request.query_params.get('course', '').strip(),
        'area': request.query_params.get('area', '').strip(),
        'city': request.query_params.get('city', '').strip(),
        'province': request.query_params.get('province', '').strip(),
        'date_field': request.query_params.get('date_field', 'created_at').strip(),
        'date_from': request.query_params.get('date_from', '').strip(),
        'date_to': request.query_params.get('date_to', '').strip(),
    }

    for query_name, field_name in (
        ('company_id', 'company_id'),
        ('position_id', 'position_id'),
        ('batch_id', 'batch_id'),
        ('institute_id', 'batch__institute_id'),
        ('program_id', 'batch__program_id'),
    ):
        value, error = _positive_int(request.query_params.get(query_name), query_name)
        if error:
            return Response({'error': error}, status=400)
        applied_filters[query_name] = value
        if value and query_name not in ('institute_id', 'program_id'):
            placements = placements.filter(**{field_name: value})

    batch_scope = {key: applied_filters[key] for key in ('institute_id', 'program_id') if applied_filters[key]}
    placements = placements.filter(batch_visibility_q(**batch_scope, prefix='batch__'))
    if batch_scope and request.user.role == 'instructor' and not managed_batches(request.user).filter(batch_visibility_q(**batch_scope)).exists():
        return Response({'error': 'No accessible batches in this scope.'}, status=404)

    if applied_filters['course']:
        placements = placements.filter(student__course__iexact=applied_filters['course'])
    if applied_filters['area']:
        area = applied_filters['area']
        placements = placements.filter(
            Q(company__address__city__icontains=area)
            | Q(company__address__municipality__icontains=area)
            | Q(company__address__province__icontains=area)
            | Q(company__address__region__icontains=area)
        )
    if applied_filters['city']:
        city = applied_filters['city']
        placements = placements.filter(
            Q(company__address__city__icontains=city)
            | Q(company__address__municipality__icontains=city)
        )
    if applied_filters['province']:
        placements = placements.filter(
            company__address__province__icontains=applied_filters['province'],
        )

    date_field = applied_filters['date_field']
    if date_field not in ('created_at', 'approved_at'):
        return Response({
            'error': 'date_field must be created_at or approved_at.',
        }, status=400)
    parsed_dates = {}
    for query_name in ('date_from', 'date_to'):
        raw_value = applied_filters[query_name]
        if not raw_value:
            continue
        parsed_value = parse_date(raw_value)
        if parsed_value is None:
            return Response({
                'error': f'{query_name} must use YYYY-MM-DD format.',
            }, status=400)
        parsed_dates[query_name] = parsed_value
    if (
        parsed_dates.get('date_from')
        and parsed_dates.get('date_to')
        and parsed_dates['date_from'] > parsed_dates['date_to']
    ):
        return Response({'error': 'date_from cannot be after date_to.'}, status=400)
    if parsed_dates:
        placements = placements.annotate(_report_date=TruncDate(date_field, tzinfo=PROJECT_TIMEZONE))
    if parsed_dates.get('date_from'):
        placements = placements.filter(_report_date__gte=parsed_dates['date_from'])
    if parsed_dates.get('date_to'):
        placements = placements.filter(_report_date__lte=parsed_dates['date_to'])

    if report_type == 'company_placements':
        placements = placements.order_by(
            'company__name', 'position__title', 'student__name', 'id',
        )
    elif report_type == 'student_placements':
        placements = placements.order_by(
            'student__name', '-updated_at', '-id',
        )
    else:
        placements = placements.order_by('-updated_at', '-id')

    position_ids = list(placements.values_list('position_id', flat=True).distinct())
    occupied = dict(allocated_approvals(position_id__in=position_ids).values('position_id').annotate(n=Count('id')).values_list('position_id', 'n'))
    capacity_by_position = {
        row['id']: {
            'approved_count': occupied.get(row['id'], 0),
            'slots_available': row['slots_available'],
        }
        for row in Position.objects.filter(id__in=position_ids).values('id', 'slots_available')
    }
    records = [
        _serialize_placement_report_record(placement, capacity_by_position)
        for placement in attach_placement_evidence(placements)
    ]
    status_counts = {status_name: 0 for status_name in valid_statuses}
    for record in records:
        status_counts[record['status']] += 1

    unique_positions = set()
    unique_companies = set()
    unique_students = set()
    for record in records:
        unique_positions.add(record['position']['id'])
        unique_companies.add(record['company']['id'])
        unique_students.add(record['student']['id'])

    summary = {
        'total_records': len(records),
        'unique_students': len(unique_students),
        'unique_companies': len(unique_companies),
        'unique_positions': len(unique_positions),
        'status_counts': status_counts,
        'slots_available': sum(
            capacity_by_position[position_id]['slots_available']
            for position_id in unique_positions
        ),
        'approved_count': sum(
            capacity_by_position[position_id]['approved_count']
            for position_id in unique_positions
        ),
    }
    summary['remaining_slots'] = max(
        summary['slots_available'] - summary['approved_count'], 0,
    )

    return Response({
        'report_type': report_type,
        'timezone': str(PROJECT_TIMEZONE),
        'capacity_scope': 'Positions appearing in this report; occupancy includes all current approvals.',
        'scope_note': 'Includes institute-shared batch records with full rosters; program views can overlap.' if placements.filter(batch__program__isnull=True, batch__institute__isnull=False).exists() else '',
        'generated_at': timezone.now(),
        'generated_by': {
            'id': request.user.id,
            'name': request.user.name,
            'role': request.user.role,
        },
        'filters': applied_filters,
        'summary': summary,
        'records': records,
    })
