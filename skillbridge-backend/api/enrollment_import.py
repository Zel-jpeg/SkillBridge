"""Authoritative, side-effect-free enrollment review and atomic confirmation."""
import hashlib
import json
import logging
import re
import unicodedata
from collections import Counter

from django.core import signing
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Q, Exists, OuterRef
from django.db.models.functions import Lower

from .models import Batch, BatchEnrollment, ManagementAction, User, OJTPlacement
from .name_formatting import format_person_name
from .program_scope import matches_program

logger = logging.getLogger(__name__)
MAX_ROWS = 1000
READY = ('ready', 'existing_student')


def key(value):
    return re.sub(r'[^a-z0-9]', '', str(value).lower())


def email_component(value):
    value = str(value).strip().lower()
    value = re.sub('[‐‑‒–—−]', '-', value)
    value = unicodedata.normalize('NFKD', value)
    value = ''.join(c for c in value if not unicodedata.combining(c))
    value = re.sub(r'[^a-z0-9-]', '', value)
    return re.sub('-+', '-', value).strip('-')


def generate_dnsc_email(first_name, last_name):
    first, last = email_component(first_name), email_component(last_name)
    return f'{last}.{first}@dnsc.edu.ph' if first and last else ''


format_student_name = format_person_name


def normalize_program(value):
    normalized = key(value)
    return {
        'bsit': 'BSIT', 'bachelorofscienceininformationtechnology': 'BSIT',
        'bsis': 'BSIS', 'bachelorofscienceininformationsystems': 'BSIS',
        'bachelorofscienceininformationsystem': 'BSIS',
    }.get(normalized, str(value).strip().upper())


def normalize_row(item, index, program=None):
    values = {key(k): v for k, v in item.items()}
    def field(*aliases):
        return next((str(values[k]).strip() for k in aliases if values.get(k) is not None), '')
    ids = [values[k] for k in ('schoolid', 'studentnumber', 'studentid') if k in values]
    first, last = format_student_name(field('firstname')), format_student_name(field('lastname'))
    email = field('email').lower()
    source = field('emailsource')
    if not email:
        email, source = generate_dnsc_email(first, last), 'Generated'
    elif source not in ('Generated', 'Edited'):
        source = 'Provided'
    name_edited = values.get('nameedited') is True
    display_name = field('name') or ' '.join(filter(None, (first, last)))
    row = {
        'source_row': item.get('source_row', index + 1),
        'worksheet': field('worksheet')[:100],
        'school_id': field('schoolid', 'studentnumber', 'studentid'),
        'first_name': first, 'last_name': last,
        'name': ' '.join(display_name.split()) if name_edited else format_student_name(display_name),
        'name_edited': name_edited,
        'course': normalize_program(field('course', 'program')),
        'year_level': field('yearlevel'), 'email': email, 'email_source': source,
        'status': 'ready', 'issues': [], 'existing_student': False,
        'login_method': field('loginmethod') or 'google',
    }
    issues = row['issues']
    if row['login_method'] not in ('google', 'manual'):
        issues.append('Choose Google or manual sign-in.')
    if any(not isinstance(v, str) for v in ids) or not re.fullmatch(r'\d{4}-\d{5}', row['school_id']):
        issues.append('Student ID must be text in YYYY-NNNNN format.')
    if len({str(v).strip() for v in ids}) > 1:
        issues.append('Student ID aliases disagree.')
    if not row['name'] or len(row['name']) > 255:
        issues.append('A display name of 1–255 characters is required.')
    # Legacy templates provide a full name and email; never guess their split.
    if field('format') == 'iams' or first or last or source == 'Generated':
        if not email_component(first) or not email_component(last):
            issues.append('Correct the missing or unusable first and last names.')
    try:
        validate_email(email)
        if len(email) > 254:
            raise ValidationError('length')
    except ValidationError:
        issues.append('A valid email address is required.')
    if issues:
        row['status'] = 'invalid'
    supported = matches_program(field('course', 'program'), program) if program else row['course'] in ('BSIT', 'BSIS')
    row['program_supported'] = supported
    if supported and program:
        row['course'] = program.code
    if not supported:
        row['status'] = 'unsupported'
        issues.append(f'Use {program.code} or one of its configured program aliases for this batch.' if program else
                      'This batch accepts its existing BSIT/BSIS program labels.')
    row['format'] = field('format')
    return row


def match_row(row, batch, lock=False, matched_users=None, enrolled_ids=None, active_conflicts=None):
    if row['status'] not in READY:
        return row, None
    if matched_users is None:
        query = User.objects.filter(Q(school_id=row['school_id']) | Q(email__iexact=row['email'])).annotate(
            has_saved_batch_approval=Exists(OJTPlacement.objects.filter(student_id=OuterRef('pk'), batch=batch, status='approved')))
        users = list(query.select_for_update() if lock else query)
    else:
        users = matched_users
    student = users[0] if len(users) == 1 else None
    mapped_program_conflict = False
    if student and student.program_id:
        if batch.program_id:
            mapped_program_conflict = student.program_id != batch.program_id
        else:
            mapped_program_conflict = (not batch.institute_id or student.program.institute_id != batch.institute_id
                                       or normalize_program(student.program.code) != row['course'])
    if users and (len(users) != 1 or student.role != 'student' or not student.is_active
                  or student.email.lower() != row['email']
                  or (student.school_id and student.school_id != row['school_id'])
                  or mapped_program_conflict
                  or (student.course and not (matches_program(student.course, batch.program) if batch.program_id else
                                              normalize_program(student.course) == row['course']))):
        row.update(status='conflict', issues=['Existing account identity or program conflicts; ask an administrator to resolve it.'])
        return row, None
    if student:
        row['existing_student'] = True
        row['login_method'] = student.sign_in_method
        if (student.pk in active_conflicts if active_conflicts is not None else
                BatchEnrollment.objects.filter(student=student, batch__status='active').exclude(batch=batch).exists()):
            row.update(status='conflict', issues=['This student already has an active batch. Ask authorized staff to review a transfer before enrolling here.'])
            return row, None
        already = (BatchEnrollment.objects.filter(batch=batch, student=student).exists()
                   if enrolled_ids is None else student.pk in enrolled_ids)
        if not already and getattr(student, 'has_saved_batch_approval', True):
            from .placement_scope import enrollment_allocation_conflict
            allocation_error = enrollment_allocation_conflict(student, batch)
            if allocation_error:
                row.update(status='conflict', issues=[allocation_error])
                return row, None
        row['status'] = 'already_enrolled' if already else 'existing_student'
    elif row['login_method'] == 'google' and not row['email'].endswith('@dnsc.edu.ph'):
        row.update(status='invalid', google_requires_dnsc=True,
                   issues=['Google login requires a @dnsc.edu.ph email. Choose Manual login to use this address.'])
    return row, student


def review_rows(items, batch):
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_ROWS or any(not isinstance(i, dict) for i in items):
        raise ValueError(f'Provide 1–{MAX_ROWS} student rows.')
    rows = [normalize_row(item, i, batch.program if batch.program_id else None) for i, item in enumerate(items)]
    ids, emails = Counter(r['school_id'] for r in rows), Counter(r['email'] for r in rows)
    # One identity query and one enrollment query, even for multi-sheet imports.
    users = list(User.objects.annotate(normalized_email=Lower('email'),
        has_saved_batch_approval=Exists(OJTPlacement.objects.filter(student_id=OuterRef('pk'), batch=batch, status='approved'))).filter(
        Q(school_id__in=[sid for sid in ids if sid]) | Q(normalized_email__in=[email for email in emails if email])))
    by_id, by_email = {}, {}
    for user in users:
        if user.school_id:
            by_id.setdefault(user.school_id, []).append(user)
        by_email.setdefault(user.email.lower(), []).append(user)
    memberships = list(BatchEnrollment.objects.filter(student_id__in=[u.pk for u in users])
                       .values_list('student_id', 'batch_id', 'batch__status'))
    enrolled_ids = {sid for sid, bid, _ in memberships if bid == batch.pk}
    active_conflicts = {sid for sid, bid, state in memberships if bid != batch.pk and state == 'active'}
    for row in rows:
        if (row['school_id'] and ids[row['school_id']] > 1) or (row['email'] and emails[row['email']] > 1):
            row.update(status='duplicate', issues=row['issues'] + ['Repeated Student ID or email in this file; remove or correct duplicate rows.'])
        else:
            matches = {u.pk: u for u in by_id.get(row['school_id'], []) + by_email.get(row['email'], [])}
            match_row(row, batch, matched_users=list(matches.values()), enrolled_ids=enrolled_ids, active_conflicts=active_conflicts)
    return rows


def summary(rows):
    counts = Counter(r['status'] for r in rows)
    return {'total': len(rows), 'ready': sum(counts[s] for s in READY),
            'existing_students': sum(r.get('existing_student', False) for r in rows),
            **{s: counts[s] for s in ('already_enrolled', 'duplicate', 'invalid', 'conflict', 'enrolled', 'skipped', 'failed')},
            'unsupported': sum(not r.get('program_supported', r['course'] in ('BSIT', 'BSIS')) for r in rows),
            'notifications_queued': sum(r.get('notification_status') == 'queued' for r in rows),
            'notifications_held': sum(r.get('notification_status') == 'held' for r in rows),
            'notifications_failed': sum(r.get('notification_status') == 'dispatch_failed' for r in rows)}


def digest(items):
    return hashlib.sha256(json.dumps(items, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def review_context(batch):
    program = batch.program if batch.program_id else None
    return [batch.instructor_id, batch.institute_id, batch.program_id,
            [program.code, program.name, program.aliases, program.is_active, program.institute.is_active] if program else None]


def review_token(rows, batch, actor):
    return signing.dumps({'digest': digest(rows), 'batch': batch.pk, 'actor': actor.pk,
                         'context': review_context(batch)}, salt='enrollment-review')


def verify_token(token, rows, batch, actor):
    if not isinstance(token, str) or not isinstance(rows, list):
        return False
    try:
        payload = signing.loads(token, salt='enrollment-review', max_age=1800)
        return payload == {'digest': digest(rows), 'batch': batch.pk, 'actor': actor.pk, 'context': review_context(batch)}
    except (signing.BadSignature, TypeError):
        return False


def confirm_rows(items, batch, notify):
    rows = review_rows(items, batch)
    for row, reviewed in zip(rows, items):
        # A blocked preview row must never become eligible merely because its
        # aliases were canonicalized or a database conflict changed afterward.
        if reviewed.get('status') not in READY:
            row.update(status=reviewed.get('status', 'skipped'), issues=reviewed.get('issues', []))
        row['notification_status'] = 'skipped'
        if row['status'] == 'already_enrolled':
            row['notification_status'] = 'skipped_existing_enrollment'
        if row['status'] not in READY:
            continue
        try:
            with transaction.atomic():
                # Serialize enrollment/archive decisions for this batch; identity
                # uniqueness is also enforced by database constraints across batches.
                locked_batch = Batch.objects.select_for_update().get(pk=batch.pk)
                if locked_batch.status != 'active':
                    row.update(status='skipped', issues=['Batch is no longer active.'])
                    continue
                row, student = match_row(row, locked_batch, lock=True)
                if row['status'] not in READY:
                    if row['status'] == 'already_enrolled':
                        row['notification_status'] = 'skipped_existing_enrollment'
                    continue
                new_account = student is None
                if new_account:
                    student = User.objects.create_user(email=row['email'], name=row['name'], role='student',
                        school_id=row['school_id'], course=row['course'], is_approved=True,
                        program_id=locked_batch.program_id,
                        **({'department': locked_batch.program.institute.name} if locked_batch.program_id else {}))
                else:
                    first_enrollment = (not student.is_approved and not student.school_id
                                        and not BatchEnrollment.objects.filter(student=student).exists())
                    student.is_approved = True
                    update_fields = ['is_approved']
                    if first_enrollment:
                        student.name = row['name']
                        update_fields.append('name')
                    student.school_id = student.school_id or row['school_id']
                    student.course = student.course or row['course']
                    update_fields.extend(['school_id', 'course'])
                    if locked_batch.program_id and not student.program_id:
                        student.program_id = locked_batch.program_id
                        student.course = locked_batch.program.code
                        student.department = locked_batch.program.institute.name
                        update_fields.extend(['program', 'department'])
                    student.save(update_fields=update_fields)
                returning = (BatchEnrollment.objects.filter(student=student).exists()
                             or student.responses.exists() or student.ojt_placements.exists())
                enrollment, created = BatchEnrollment.objects.get_or_create(batch=locked_batch, student=student,
                    defaults={'profile_review_required': returning})
                if created and ManagementAction.objects.filter(action='enrollment.remove', target_type='student',
                                                              target_id=student.pk, batch_id_snapshot=locked_batch.pk).exists():
                    # Reconcile retained evidence through the usual gates, never
                    # reset attempts or directly force a finalized/current flag.
                    from .combined_competency import ensure_combined
                    ensure_combined(student, locked_batch)
                row.update(status='enrolled' if created else 'already_enrolled', id=student.pk, enrollment_id=enrollment.pk)
                if created:
                    # The durable intent commits with enrollment. Network IO is
                    # exclusively the worker's responsibility, after this commits.
                    if new_account and row['login_method'] == 'manual':
                        from .account_credentials import invite_manual
                        invite_manual(student, actor=None, enrollment=enrollment)
                        row['notification_status'] = 'queued'
                        continue
                    try:
                        with transaction.atomic():
                            outcome = notify(student, enrollment.pk)
                        row['notification_status'] = outcome if outcome in ('queued', 'held') else 'queued' if outcome else 'dispatch_failed'
                    except Exception:
                        logger.warning('Enrollment notification persistence failed enrollment_id=%s', enrollment.pk)
                        row['notification_status'] = 'dispatch_failed'
                else:
                    row['notification_status'] = 'skipped_existing_enrollment'
        except IntegrityError:
            row.update(status='conflict', issues=['Identity changed during confirmation. Preview again.'], notification_status='skipped')
        except Exception:
            logger.warning('Enrollment row failed batch_id=%s', batch.pk)
            row.update(status='failed', issues=['Enrollment failed for this row. Preview again before retrying.'], notification_status='skipped')
    return rows
