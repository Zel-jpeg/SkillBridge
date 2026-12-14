from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
import uuid


class Institute(models.Model):
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default='')
    image_key = models.CharField(max_length=120, null=True, blank=True)
    banner_color = models.PositiveSmallIntegerField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name', 'id']
        constraints = [
            models.UniqueConstraint(models.functions.Lower('code'), name='unique_institute_code'),
            models.UniqueConstraint(models.functions.Lower('name'), name='unique_institute_name'),
            models.CheckConstraint(condition=models.Q(banner_color__isnull=True) | models.Q(banner_color__lte=11),
                                   name='institute_banner_color_range'),
        ]

    def __str__(self):
        return self.name


class Program(models.Model):
    institute = models.ForeignKey(Institute, on_delete=models.PROTECT, related_name='programs')
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default='')
    aliases = models.JSONField(default=list, blank=True)
    image_key = models.CharField(max_length=120, null=True, blank=True)
    banner_color = models.PositiveSmallIntegerField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name', 'id']
        constraints = [
            models.UniqueConstraint(models.functions.Lower('code'), 'institute', name='unique_program_code_institute'),
            models.UniqueConstraint(models.functions.Lower('name'), 'institute', name='unique_program_name_institute'),
            models.CheckConstraint(condition=models.Q(banner_color__isnull=True) | models.Q(banner_color__lte=11),
                                   name='program_banner_color_range'),
        ]

    def __str__(self):
        return self.name


# ── User Manager ────────────────────────────────────────────────────────────
class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('Email is required')
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('role', 'admin')
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        return self.create_user(email, password, **extra_fields)


# ── User ────────────────────────────────────────────────────────────────────
class User(AbstractBaseUser, PermissionsMixin):
    ROLE_CHOICES = [
        ('student',    'Student'),
        ('instructor', 'Instructor'),
        ('admin',      'Admin'),
    ]

    email        = models.EmailField(unique=True)
    name         = models.CharField(max_length=255)
    role         = models.CharField(max_length=20, choices=ROLE_CHOICES)
    school_id = models.CharField(max_length=20, blank=True, default='')
    course       = models.CharField(max_length=100, blank=True)
    program = models.ForeignKey(Program, null=True, blank=True, on_delete=models.PROTECT, related_name='students')
    department   = models.CharField(max_length=255, blank=True, default='')
    phone        = models.CharField(max_length=20, blank=True)
    address      = models.JSONField(blank=True, null=True)
    photo_url    = models.TextField(blank=True)
    is_approved  = models.BooleanField(default=False)
    is_active    = models.BooleanField(default=True)
    is_staff     = models.BooleanField(default=False)
    created_at   = models.DateTimeField(auto_now_add=True)
    login_method = models.CharField(max_length=8, blank=True, default='', db_default='')
    google_subject = models.CharField(max_length=255, unique=True, null=True, blank=True)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    temporary_password_until = models.DateTimeField(null=True, blank=True)
    verified_recovery_email = models.EmailField(blank=True, default='', db_default='')

    @property
    def sign_in_method(self):
        return self.login_method or ('manual' if self.role == 'admin' else 'google')

    # ↓ These two lines fix the clash
    groups = models.ManyToManyField(
        'auth.Group', blank=True, related_name='api_users'
    )
    user_permissions = models.ManyToManyField(
        'auth.Permission', blank=True, related_name='api_users'
    )

    objects = UserManager()

    USERNAME_FIELD  = 'email'
    REQUIRED_FIELDS = ['name', 'role']

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['school_id'], condition=~models.Q(school_id=''),
                                    name='unique_populated_school_id'),
            models.UniqueConstraint(models.functions.Lower('email'), name='unique_normalized_user_email'),
        ]

    def save(self, *args, **kwargs):
        if self.name and self.role != 'student':
            self.name = self.name.title()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.name} ({self.role})'


class InstructorAssignment(models.Model):
    instructor = models.ForeignKey(User, on_delete=models.PROTECT, related_name='program_assignments')
    program = models.ForeignKey(Program, on_delete=models.PROTECT, related_name='instructor_assignments')
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='created_program_assignments')
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='updated_program_assignments')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['instructor', 'program'], name='unique_instructor_program_assignment')]


# ── Batch ────────────────────────────────────────────────────────────────────
class Batch(models.Model):
    STATUS_CHOICES = [('active', 'Active'), ('archived', 'Archived')]

    name        = models.CharField(max_length=100)               # e.g. "AY 2025-2026"
    institute = models.ForeignKey(Institute, null=True, blank=True, on_delete=models.PROTECT, related_name='batches')
    program = models.ForeignKey(Program, null=True, blank=True, on_delete=models.PROTECT, related_name='batches')
    framework = models.ForeignKey('CompetencyFramework', null=True, blank=True, on_delete=models.PROTECT, related_name='batches')
    instructor  = models.ForeignKey(User, on_delete=models.CASCADE, related_name='batches')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_batches')
    status      = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')
    archived_at = models.DateTimeField(blank=True, null=True)
    closeout_snapshots = models.JSONField(default=list, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


# ── Batch Enrollment (Student ↔ Batch) ───────────────────────────────────────
class BatchEnrollment(models.Model):
    batch   = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='enrollments')
    student = models.ForeignKey(User,  on_delete=models.CASCADE, related_name='enrollments')
    enrolled_at = models.DateTimeField(auto_now_add=True)
    profile_confirmed_at = models.DateTimeField(null=True, blank=True)
    profile_review_required = models.BooleanField(default=False)
    # IDs retain their student-facing number even when a card is withdrawn.
    assessment_order = models.JSONField(default=list, blank=True)

    class Meta:
        unique_together = ('batch', 'student')


# ── Skill Category ───────────────────────────────────────────────────────────
class CompetencyFramework(models.Model):
    program = models.ForeignKey(Program, on_delete=models.PROTECT, related_name='competency_frameworks')
    version = models.PositiveIntegerField()
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True, default='')
    is_active = models.BooleanField(default=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    source_framework = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='revisions')
    creation_key = models.UUIDField(default=uuid.uuid4)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='created_frameworks')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-version', 'id']
        constraints = [models.UniqueConstraint(fields=['program', 'version'], name='unique_framework_program_version'),
            models.UniqueConstraint(fields=['program', 'creation_key'], name='unique_framework_program_request'),
            models.CheckConstraint(condition=models.Q(version__gte=1), name='framework_version_positive')]


class InstituteSkill(models.Model):
    institute = models.ForeignKey(Institute, on_delete=models.PROTECT, related_name='shared_skills')
    name = models.CharField(max_length=100)
    description = models.TextField()
    tags = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(models.functions.Lower('name'), 'institute',
            name='unique_shared_skill_name_institute')]


class SkillCategory(models.Model):
    name        = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    tags        = models.JSONField(default=list, blank=True)
    created_by  = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    created_at  = models.DateTimeField(auto_now_add=True)
    framework = models.ForeignKey(CompetencyFramework, null=True, blank=True, on_delete=models.PROTECT, related_name='categories')
    source_category = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='revisions')

    class Meta:
        constraints = [models.UniqueConstraint(models.functions.Lower('name'), 'framework',
            condition=models.Q(framework__isnull=False), name='unique_category_name_framework')]

    def __str__(self):
        return self.name


# ── Assessment ───────────────────────────────────────────────────────────────
class AssessmentTemplate(models.Model):
    creator = models.ForeignKey(User, on_delete=models.PROTECT)
    program = models.ForeignKey(Program, null=True, on_delete=models.PROTECT)
    # Sharing is explicit. Publishing a newer private version does not expose its key.
    shared_revision = models.PositiveIntegerField(default=0)
    archived_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)


class AssessmentTemplateVersion(models.Model):
    template = models.ForeignKey(AssessmentTemplate, on_delete=models.PROTECT, related_name='versions')
    revision = models.PositiveIntegerField()
    title = models.CharField(max_length=255)
    duration_minutes = models.PositiveIntegerField()
    framework = models.ForeignKey(CompetencyFramework, null=True, on_delete=models.PROTECT)
    questions = models.JSONField()
    question_count = models.PositiveIntegerField()
    fingerprint = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['template', 'revision'], name='unique_assessment_template_revision'),
            models.CheckConstraint(condition=models.Q(revision__gte=1), name='positive_assessment_template_revision'),
        ]


class Assessment(models.Model):
    bank_version = models.ForeignKey(AssessmentTemplateVersion, on_delete=models.PROTECT, null=True, blank=True)
    PUBLICATION_DRAFT = 'draft'
    PUBLICATION_PUBLISHED = 'published'
    PUBLICATION_CLOSED = 'closed'
    PUBLICATION_CHOICES = [
        (PUBLICATION_DRAFT, 'Draft'),
        (PUBLICATION_PUBLISHED, 'Published'),
        (PUBLICATION_CLOSED, 'Closed'),
    ]
    title            = models.CharField(max_length=255)
    created_by       = models.ForeignKey(User, on_delete=models.CASCADE, related_name='assessments')
    batch            = models.ForeignKey(Batch, on_delete=models.SET_NULL, null=True, blank=True)
    framework        = models.ForeignKey('CompetencyFramework', on_delete=models.PROTECT, null=True, blank=True, related_name='assessments')
    duration_minutes = models.PositiveIntegerField(default=60)
    # Legacy UI flag: always mirrors publication_status. Batch archive is checked
    # separately and never changes either field.
    is_active        = models.BooleanField(default=True)
    publication_status = models.CharField(max_length=20, choices=PUBLICATION_CHOICES, default=PUBLICATION_PUBLISHED)
    is_required = models.BooleanField(default=True)
    include_in_competency = models.BooleanField(default=True)
    display_order = models.PositiveIntegerField(default=0)
    available_at = models.DateTimeField(null=True, blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='archived_assessments')
    created_at       = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=models.Q(archived_at__isnull=True) | models.Q(publication_status__in=['draft', 'closed']),
            name='assessment_archive_nonpublished',
        )]

    @property
    def is_archived(self):
        return self.archived_at is not None

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        self.is_active = self.publication_status == self.PUBLICATION_PUBLISHED
        if kwargs.get('update_fields') is not None:
            kwargs['update_fields'] = set(kwargs['update_fields']) | {'is_active'}
        super().save(*args, **kwargs)


# ── Question ─────────────────────────────────────────────────────────────────
class BankQuestion(models.Model):
    creator = models.ForeignKey(User, on_delete=models.PROTECT)
    program = models.ForeignKey(Program, on_delete=models.PROTECT)
    category = models.ForeignKey(SkillCategory, on_delete=models.PROTECT)
    category_label = models.CharField(max_length=500)
    question_text = models.TextField()
    question_type = models.CharField(max_length=20)
    shared = models.BooleanField(default=False)
    revision = models.PositiveIntegerField(default=1)
    fingerprint = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    archived_at = models.DateTimeField(null=True)
    archived_by = models.ForeignKey(User, on_delete=models.PROTECT, null=True, related_name='+')

    class Meta:
        indexes = [
            models.Index(fields=['creator', 'archived_at', '-updated_at']),
            models.Index(fields=['program', 'shared', 'archived_at', '-updated_at']),
            models.Index(fields=['program', 'fingerprint']),
            models.Index(fields=['category', 'question_type']),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(revision__gte=1), name='bank_revision_positive'),
            models.CheckConstraint(condition=models.Q(question_type__in=['mcq', 'truefalse', 'identification']),
                                   name='bank_supported_type'),
        ]


class BankChoice(models.Model):
    parent = models.ForeignKey(BankQuestion, on_delete=models.CASCADE, related_name='choices')
    ordinal = models.PositiveSmallIntegerField()
    text = models.TextField()
    is_correct = models.BooleanField()

    class Meta:
        ordering = ['ordinal']
        constraints = [
            models.UniqueConstraint(fields=['parent', 'ordinal'], name='bank_choice_order'),
            models.UniqueConstraint(fields=['parent'], condition=models.Q(is_correct=True), name='bank_one_key'),
            models.CheckConstraint(condition=~models.Q(text=''), name='bank_nonempty_option'),
        ]


class Question(models.Model):
    TYPE_CHOICES = [
        ('mcq',            'Multiple Choice'),
        ('truefalse',      'True/False'),
        ('identification', 'Identification'),
    ]

    assessment      = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='questions')
    skill_category  = models.ForeignKey(SkillCategory, on_delete=models.PROTECT, null=True)
    # Staff-only import provenance. Never a substitute for skill_category.
    source_category = models.CharField(max_length=500, blank=True, null=True)
    bank_question = models.ForeignKey(BankQuestion, on_delete=models.PROTECT, null=True, blank=True, related_name='copies')
    bank_revision = models.PositiveIntegerField(null=True, blank=True)
    question_text   = models.TextField()
    question_type   = models.CharField(max_length=20, choices=TYPE_CHOICES, default='mcq')
    question_order  = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['question_order']
        constraints = [
            models.CheckConstraint(condition=(
                models.Q(bank_question__isnull=True, bank_revision__isnull=True) |
                models.Q(bank_question__isnull=False, bank_revision__isnull=False, bank_revision__gte=1)
            ), name='bank_copy_source_pair'),
        ]

    def __str__(self):
        return f'Q{self.question_order}: {self.question_text[:60]}'


# ── Answer Choice ─────────────────────────────────────────────────────────────
class AnswerChoice(models.Model):
    question    = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='choices')
    choice_text = models.TextField()
    is_correct  = models.BooleanField(default=False)

    def __str__(self):
        return f'{"✓" if self.is_correct else "✗"} {self.choice_text[:60]}'


# ── Student Response (one per student per assessment) ────────────────────────
class StudentResponse(models.Model):
    STATUS_IN_PROGRESS = 'in_progress'
    STATUS_SUBMITTED = 'submitted'
    STATUS_STOPPED = 'stopped'
    STATUS_CHOICES = [
        (STATUS_IN_PROGRESS, 'In progress'),
        (STATUS_SUBMITTED, 'Submitted'),
        (STATUS_STOPPED, 'Stopped'),
    ]

    student         = models.ForeignKey(User, on_delete=models.CASCADE, related_name='responses')
    assessment      = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='responses')
    started_at      = models.DateTimeField(null=True, blank=True)   # set on first question load (timer anti-cheat)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    due_at_snapshot = models.DateTimeField(null=True, blank=True)
    extra_time_seconds = models.PositiveIntegerField(default=0)
    submitted_at    = models.DateTimeField(null=True, blank=True)   # set on submit (null = in progress)
    retake_allowed  = models.BooleanField(default=False)
    question_layout = models.JSONField(default=dict, blank=True)
    status                  = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_IN_PROGRESS)
    stopped_reason          = models.CharField(max_length=50, blank=True, default='')
    stopped_reason_display  = models.CharField(max_length=255, blank=True, default='')
    stopped_at              = models.DateTimeField(null=True, blank=True)
    violation_count         = models.PositiveIntegerField(default=0)
    violation_events        = models.JSONField(default=list, blank=True)
    is_flagged              = models.BooleanField(default=False)

    draft_answers = models.JSONField(default=list, blank=True)
    draft_revision = models.BigIntegerField(default=0)
    interruption_events = models.JSONField(default=list, blank=True)
    retake_request_status = models.CharField(max_length=12, default='', blank=True, db_index=True)
    retake_request_id = models.CharField(max_length=36, default='', blank=True)
    retake_explanation = models.CharField(max_length=500, default='', blank=True)
    retake_no_image_reason = models.TextField(default='', blank=True)
    retake_image_key = models.CharField(max_length=180, default='', blank=True)
    retake_requested_at = models.DateTimeField(null=True, blank=True)
    retake_reviewed_at = models.DateTimeField(null=True, blank=True)
    retake_reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='reviewed_retakes')
    retake_review_note = models.TextField(default='', blank=True)

    class Meta:
        unique_together = ('student', 'assessment')

    def __str__(self):
        return f'{self.student.name} → {self.assessment.title}'


# ── Response Answer (one per question per response) ───────────────────────────
class ResponseAnswer(models.Model):
    response        = models.ForeignKey(StudentResponse, on_delete=models.CASCADE, related_name='answers')
    question        = models.ForeignKey(Question, on_delete=models.CASCADE)
    selected_choice = models.ForeignKey(AnswerChoice, on_delete=models.SET_NULL, null=True, blank=True)
    text_answer     = models.TextField(blank=True, default='')     # used for identification questions


# ── Skill Score (auto-computed after submit) ──────────────────────────────────
class SkillScore(models.Model):
    student        = models.ForeignKey(User, on_delete=models.CASCADE, related_name='skill_scores')
    assessment     = models.ForeignKey(Assessment, on_delete=models.CASCADE)
    skill_category = models.ForeignKey(SkillCategory, on_delete=models.PROTECT)
    raw_score      = models.PositiveIntegerField(default=0)
    max_score      = models.PositiveIntegerField(default=0)
    percentage     = models.FloatField(default=0.0)

    class Meta:
        unique_together = ('student', 'assessment', 'skill_category')


class AssessmentAttemptHistory(models.Model):
    """Immutable snapshot of a finalized attempt before its approved retake."""

    response = models.ForeignKey(StudentResponse, on_delete=models.CASCADE, related_name='prior_attempts')
    attempt_number = models.PositiveIntegerField()
    status = models.CharField(max_length=20)
    started_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    due_at_snapshot = models.DateTimeField(null=True, blank=True)
    extra_time_seconds = models.PositiveIntegerField(default=0)
    submitted_at = models.DateTimeField(null=True, blank=True)
    stopped_at = models.DateTimeField(null=True, blank=True)
    stopped_reason = models.CharField(max_length=50, blank=True, default='')
    is_flagged = models.BooleanField(default=False)
    violation_count = models.PositiveIntegerField(default=0)
    violation_events = models.JSONField(default=list, blank=True)
    question_layout = models.JSONField(default=dict, blank=True)
    answers = models.JSONField(default=list, blank=True)
    category_scores = models.JSONField(default=list, blank=True)
    archived_at = models.DateTimeField(auto_now_add=True)
    interruption_events = models.JSONField(default=list, blank=True)
    retake_request = models.JSONField(default=dict, blank=True)

    class Meta:
        unique_together = ('response', 'attempt_number')


class StudentCompetencyProfile(models.Model):
    """Auditable, assessment-level narrative shared by authorized views."""

    student                 = models.ForeignKey(User, on_delete=models.CASCADE, related_name='competency_profiles')
    assessment              = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='competency_profiles')
    orientation_label       = models.CharField(max_length=160, blank=True, default='')
    orientation_summary     = models.TextField(blank=True, default='')
    competency_profile_text = models.TextField(blank=True, default='')
    development_suggestions = models.JSONField(default=list, blank=True)
    supporting_categories   = models.JSONField(default=list, blank=True)
    generated_at            = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('student', 'assessment')

    def __str__(self):
        return f'{self.student.name} — {self.orientation_label}'


class CombinedCategoryScore(models.Model):
    """Current weighted category total for one student and batch."""

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='combined_category_scores')
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='combined_category_scores')
    skill_category = models.ForeignKey(SkillCategory, on_delete=models.PROTECT)
    raw_score = models.PositiveIntegerField(default=0)
    max_score = models.PositiveIntegerField(default=0)
    percentage = models.FloatField(default=0.0)
    source_assessment_ids = models.JSONField(default=list, blank=True)
    generated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('student', 'batch', 'skill_category')


class CombinedCompetencyProfile(models.Model):
    """Auditable final narrative and source IDs, distinct from assessment profiles."""

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='combined_profiles')
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='combined_profiles')
    is_finalized = models.BooleanField(default=False)
    included_assessment_ids = models.JSONField(default=list, blank=True)
    orientation_label = models.CharField(max_length=160, blank=True, default='')
    orientation_summary = models.TextField(blank=True, default='')
    competency_profile_text = models.TextField(blank=True, default='')
    development_suggestions = models.JSONField(default=list, blank=True)
    supporting_categories = models.JSONField(default=list, blank=True)
    text_generation_version = models.CharField(max_length=80, blank=True, default='')
    active_model = models.CharField(max_length=40, blank=True, default='')
    model_used = models.CharField(max_length=40, blank=True, default='')
    ranking_input_fingerprint = models.CharField(max_length=64, blank=True, default='')
    generated_at = models.DateTimeField(auto_now=True)
    finalized_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('student', 'batch')


# ── Company ───────────────────────────────────────────────────────────────────
class Company(models.Model):
    # Only the uncached staff office endpoint serializes these fields.
    office_email = models.EmailField(blank=True, null=True)
    office_phone = models.CharField(max_length=32, blank=True, null=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    name         = models.CharField(max_length=255)
    image_key    = models.CharField(max_length=255, blank=True, default='')
    address      = models.JSONField(blank=True, null=True)   # { province, city, barangay }
    location_lat = models.FloatField(blank=True, null=True)
    location_lng = models.FloatField(blank=True, null=True)
    added_by     = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    management_program = models.ForeignKey(Program, null=True, blank=True, on_delete=models.PROTECT,
                                            related_name='managed_partners')
    created_at   = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


# ── Position ──────────────────────────────────────────────────────────────────
class Position(models.Model):
    archived_at = models.DateTimeField(null=True, blank=True)
    company         = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='positions')
    title           = models.CharField(max_length=255)
    description     = models.TextField(blank=True, default='', db_default='')
    slots_available = models.PositiveIntegerField(default=1)
    tags            = models.JSONField(default=list, blank=True)
    # NULL identifies openings saved before program eligibility was introduced.
    eligibility_configured_at = models.DateTimeField(null=True, blank=True)
    eligible_programs = models.ManyToManyField(Program, related_name='eligible_positions', blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='created_positions')
    management_program = models.ForeignKey(Program, null=True, blank=True, on_delete=models.PROTECT,
                                            related_name='managed_positions')

    def __str__(self):
        return f'{self.title} @ {self.company.name}'


# ── Position Requirement ──────────────────────────────────────────────────────
class PositionRequirement(models.Model):
    position            = models.ForeignKey(Position, on_delete=models.CASCADE, related_name='requirements')
    skill_category      = models.ForeignKey(SkillCategory, on_delete=models.PROTECT)
    required_percentage = models.FloatField(default=0.0)

    class Meta:
        unique_together = ('position', 'skill_category')


# ── Recommendation ────────────────────────────────────────────────────────────
class Recommendation(models.Model):
    student      = models.ForeignKey(User, on_delete=models.CASCADE, related_name='recommendations')
    batch        = models.ForeignKey(Batch, on_delete=models.SET_NULL, null=True, blank=True, related_name='recommendations')
    is_current   = models.BooleanField(default=True)
    position     = models.ForeignKey(Position, on_delete=models.CASCADE)
    match_score  = models.FloatField(default=0.0)
    category_score_component = models.FloatField(default=0.0)
    nlp_score_component      = models.FloatField(default=0.0)
    location_score_component = models.FloatField(default=0.0)
    model_used               = models.CharField(max_length=40, blank=True, default='')
    distance_km              = models.FloatField(blank=True, null=True)
    assessment_rank = models.PositiveIntegerField(null=True, blank=True)
    assessment_details = models.JSONField(default=dict, blank=True)
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-match_score']
        unique_together = ('student', 'batch', 'position')

    def __str__(self):
        return f'{self.student.name} → {self.position.title} ({self.match_score:.0%})'


# ── OJT Placement ───────────────────────────────────────────────────────────────────────────
class OJTPlacement(models.Model):
    # Compatibility only for issued records from 0028; no action writes this state.
    STATUS_LEGACY_COMPLETED = 'completed'
    completed_at = models.DateTimeField(null=True, blank=True)
    STATUS_SUGGESTED = 'suggested'
    STATUS_APPROVED = 'approved'
    STATUS_REMOVED = 'removed'
    STATUS_REJECTED = 'rejected'
    STATUS_CHOICES = [
        (STATUS_SUGGESTED, 'Suggested'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_LEGACY_COMPLETED, 'Legacy record'),
        (STATUS_REMOVED, 'Removed'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    student = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name='ojt_placements',
    )
    company = models.ForeignKey(
        Company, on_delete=models.PROTECT, related_name='ojt_placements',
    )
    position = models.ForeignKey(
        Position, on_delete=models.PROTECT, related_name='ojt_placements',
    )
    recommendation = models.ForeignKey(
        Recommendation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ojt_placements',
    )
    batch = models.ForeignKey(
        Batch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ojt_placements',
    )

    # These values are snapshots. Later recommendation recalculation must not
    # alter the evidence used when this placement decision was made.
    match_score_at_assignment = models.FloatField(null=True, blank=True)
    category_score_component_at_assignment = models.FloatField(null=True, blank=True)
    nlp_score_component_at_assignment = models.FloatField(null=True, blank=True)
    location_score_component_at_assignment = models.FloatField(null=True, blank=True)
    distance_km_at_assignment = models.FloatField(null=True, blank=True)

    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_SUGGESTED,
    )
    # Only the current unapproved allocation is flagged; legacy records stay false.
    is_active_suggestion = models.BooleanField(default=False)
    remarks = models.TextField(blank=True, default='')
    assigned_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ojt_assignments_made',
    )
    approved_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ojt_placements_approved',
    )
    removed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ojt_placements_removed',
    )
    rejected_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ojt_placements_rejected',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-updated_at', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'batch'],
                condition=models.Q(status='approved', batch__isnull=False),
                name='unique_approved_student_batch',
            ),
            models.UniqueConstraint(fields=['student'],
                condition=models.Q(status='approved', batch__isnull=True),
                name='unique_detached_approved_student'),
            models.UniqueConstraint(fields=['student'], condition=models.Q(is_active_suggestion=True),
                                    name='unique_active_suggestion_student'),
            models.CheckConstraint(condition=models.Q(is_active_suggestion=False) | models.Q(status='suggested'),
                                   name='active_suggestion_is_suggested'),
        ]
        indexes = [
            models.Index(fields=['position', 'status'], name='ojt_pos_status_idx'),
            models.Index(fields=['student', 'status'], name='ojt_student_status_idx'),
        ]

    def clean(self):
        errors = {}
        if self.student_id and self.student.role != 'student':
            errors['student'] = 'OJT placements can only be created for students.'
        if self.position_id and self.company_id and self.position.company_id != self.company_id:
            errors['company'] = 'Partner must match the selected position.'
        if self.recommendation_id:
            if self.recommendation.student_id != self.student_id:
                errors['recommendation'] = 'Recommendation must belong to the selected student.'
            elif self.recommendation.position_id != self.position_id:
                errors['recommendation'] = 'Recommendation must belong to the selected position.'
        if self.batch_id and self.student_id and not BatchEnrollment.objects.filter(
            batch_id=self.batch_id, student_id=self.student_id,
        ).exists():
            errors['batch'] = 'Student is not enrolled in the selected batch.'
        if errors:
            raise ValidationError(errors)

    def copy_recommendation_snapshot(self, recommendation):
        self.recommendation = recommendation
        self.match_score_at_assignment = recommendation.match_score
        self.category_score_component_at_assignment = recommendation.category_score_component
        self.nlp_score_component_at_assignment = recommendation.nlp_score_component
        self.location_score_component_at_assignment = recommendation.location_score_component
        self.distance_km_at_assignment = recommendation.distance_km
        from .recommendation_policy import approval_snapshot
        self._pending_assessment_snapshot = approval_snapshot(recommendation)

    def save(self, *args, **kwargs):
        snapshot = getattr(self, '_pending_assessment_snapshot', None)
        if self.status != self.STATUS_APPROVED or snapshot is None:
            return super().save(*args, **kwargs)
        from django.db import transaction
        from .recommendation_policy import SNAPSHOT_ACTION
        with transaction.atomic():
            result = super().save(*args, **kwargs)
            ManagementAction.objects.create(actor=self.approved_by or self.assigned_by,
                action=SNAPSHOT_ACTION, target_type='placement', target_id=self.pk,
                batch_id_snapshot=self.batch_id, metadata=snapshot)
        self._assessment_snapshot = snapshot
        del self._pending_assessment_snapshot
        return result

    def __str__(self):
        return f'{self.student.name} → {self.position.title} ({self.status})'


class NlpComparisonJob(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    program_scope = models.CharField(max_length=12)
    status = models.CharField(max_length=10, default='queued', db_index=True)
    progress = models.CharField(max_length=100, blank=True)
    result = models.JSONField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=['program_scope'], condition=models.Q(status__in=['queued', 'running']),
            name='unique_active_nlp_comparison_scope',
        )]


class RecommendationConfiguration(models.Model):
    """Singleton-style configuration for the active NLP preprocessor."""

    MODEL_CHOICES = [
        ('spacy_md', 'spaCy Medium (en_core_web_md)'),
        ('stanza_en', 'Stanza English'),
    ]

    active_model = models.CharField(max_length=20, choices=MODEL_CHOICES, default='spacy_md')
    updated_by   = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    updated_at   = models.DateTimeField(auto_now=True)

    @classmethod
    def get_active(cls):
        config, _ = cls.objects.get_or_create(pk=1, defaults={'active_model': 'spacy_md'})
        return config

    @classmethod
    def effective_model(cls, model_id):
        return model_id if model_id in dict(cls.MODEL_CHOICES) else 'spacy_md'

    @classmethod
    def current_model(cls):
        stored = cls.objects.filter(pk=1).values_list('active_model', flat=True).first()
        return cls.effective_model(stored)

    def __str__(self):
        return f'Active recommendation NLP model: {self.get_active_model_display()}'


class ChangeEvent(models.Model):
    """Small recipient-scoped invalidation metadata, never business records."""

    recipient = models.ForeignKey(User, on_delete=models.CASCADE)
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [models.Index(fields=['recipient', 'id'], name='change_recipient_cursor_idx')]


class ManagementAction(models.Model):
    """Durable staff actions; metadata excludes question content and answer keys."""

    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='management_actions')
    action = models.CharField(max_length=60)
    target_type = models.CharField(max_length=30)
    target_id = models.PositiveBigIntegerField()
    batch_id_snapshot = models.PositiveBigIntegerField(null=True, blank=True, db_index=True)
    metadata = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor_name_snapshot = models.CharField(max_length=255, blank=True, default='', db_default='')
    actor_role = models.CharField(max_length=20, blank=True, default='', db_default='')
    description = models.CharField(max_length=400, blank=True, default='', db_default='')
    status = models.CharField(max_length=20, default='success', db_default='success')
    source_key = models.CharField(max_length=120, null=True, blank=True, unique=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['actor', '-created_at', '-id'], name='audit_actor_created_idx'),
        ]


class UserNotification(models.Model):
    """A durable, independently readable delivery to one SkillBridge account."""

    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    batch = models.ForeignKey(Batch, null=True, blank=True, on_delete=models.CASCADE)
    activity = models.ForeignKey(ManagementAction, null=True, blank=True, on_delete=models.SET_NULL)
    announcement = models.ForeignKey('Announcement', null=True, blank=True, on_delete=models.CASCADE)
    source_key = models.CharField(max_length=160)
    kind = models.CharField(max_length=30)
    title = models.CharField(max_length=255)
    message = models.CharField(max_length=400, blank=True)
    destination = models.CharField(max_length=255, blank=True)
    notified_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True)
    first_opened_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ['-notified_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['recipient', 'source_key'], name='notification_recipient_source_uniq'),
        ]
        indexes = [
            models.Index(fields=['recipient', '-notified_at', '-id'], name='notice_recipient_time_idx'),
        ]


class AccountChallenge(models.Model):
    """One-use, purpose-bound account changes. Tokens are stored as digests."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(User, on_delete=models.CASCADE, related_name='account_challenges')
    purpose = models.CharField(max_length=20)
    recipient = models.EmailField()
    state = models.JSONField(default=dict)
    digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField(db_index=True)
    consumed_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [models.Index(fields=['account', 'purpose'], name='account_challenge_scope_idx')]


class Announcement(models.Model):
    """A staff-published post with audience rules evaluated when users read it."""

    publisher = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    publisher_name = models.CharField(max_length=255)
    title = models.CharField(max_length=120)
    message = models.TextField()
    audience = models.CharField(max_length=12)
    audience_role = models.CharField(max_length=20, blank=True)
    program = models.ForeignKey(Program, null=True, blank=True, on_delete=models.PROTECT)
    batches = models.ManyToManyField(Batch, blank=True)
    important = models.BooleanField(default=False)
    published_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True)
    withdrawn_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ['-published_at', '-id']


class EmailNotice(models.Model):
    """One immutable recipient/content intent, including intentional resends."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.CharField(max_length=120, unique=True)
    kind = models.CharField(max_length=30, default='account')
    student = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='email_notices')
    enrollment = models.ForeignKey(BatchEnrollment, null=True, on_delete=models.SET_NULL)
    batch_id_snapshot = models.PositiveBigIntegerField(null=True, db_index=True)
    actor = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='requested_emails')
    recipient = models.EmailField()
    recipient_name = models.CharField(max_length=255)
    subject = models.CharField(max_length=255)
    body = models.TextField()
    html_body = models.TextField(blank=True, default='')
    status = models.CharField(max_length=30, default='queued', db_index=True)
    reason = models.CharField(max_length=50, blank=True, default='')
    suppressed = models.BooleanField(default=False)
    due_at = models.DateTimeField(default=timezone.now, db_index=True)
    lease_until = models.DateTimeField(null=True)
    attempts = models.PositiveIntegerField(default=0)
    message_id = models.CharField(max_length=255, blank=True, default='', db_index=True)
    accepted_at = models.DateTimeField(null=True)
    delivered_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class EmailAttempt(models.Model):
    notice = models.ForeignKey(EmailNotice, on_delete=models.CASCADE, related_name='delivery_attempts')
    status = models.CharField(max_length=30)
    reason = models.CharField(max_length=50, blank=True, default='')
    http_status = models.PositiveIntegerField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class EmailProviderEvent(models.Model):
    fingerprint = models.CharField(max_length=64, unique=True)
    message_id = models.CharField(max_length=255, db_index=True)
    request_tag = models.CharField(max_length=50, blank=True, default='')
    event = models.CharField(max_length=30)
    occurred_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)


class EmailDispatchControl(models.Model):
    """Shared provider allowance and a short sending lease across all workers."""
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    credits = models.PositiveIntegerField(null=True)
    checked_at = models.DateTimeField(null=True)
    check_after = models.DateTimeField(null=True)
    reason = models.CharField(max_length=50, blank=True, default='')
    lease_token = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    heartbeat_at = models.DateTimeField(null=True)
    reconcile_after = models.DateTimeField(null=True)


class EmailCommand(models.Model):
    id = models.UUIDField(primary_key=True)
    actor = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    batch_id_snapshot = models.PositiveBigIntegerField()
    digest = models.CharField(max_length=64)
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
