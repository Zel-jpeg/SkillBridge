"""Render SkillBridge's existing branded email card with workflow-specific content."""

from django.template.loader import render_to_string


def render_skillbridge_email(frontend_url, *, title, lead, details=(), note='', action_label='', action_url=''):
    return render_to_string('email/skillbridge.html', {
        'frontend_url': frontend_url.rstrip('/'),
        'title': title,
        'lead': lead,
        'details': [(label, value) for label, value in details if value],
        'note': note,
        'action_label': action_label,
        'action_url': action_url,
    })


def get_instructor_email_html(name, frontend_url, instructor_id=None, department=None):
    return render_skillbridge_email(
        frontend_url, title=f'Welcome, {name}!',
        lead='Your instructor access has been approved for the SkillBridge OJT Placement System.',
        details=(('Instructor ID', instructor_id), ('Department', department)),
        note='Sign in using your DNSC Google account.',
        action_label='Sign in to SkillBridge', action_url=f'{frontend_url.rstrip("/")}/login',
    )


def get_student_enrollment_email_html(student_name, instructor_name, batch_name, frontend_url, *, manual=False):
    sign_in = 'Sign in using your existing SkillBridge email and password.' if manual else (
        'Sign in using your DNSC Google account.'
    )
    return render_skillbridge_email(
        frontend_url, title=f'You’re enrolled, {student_name}',
        lead='Your OJT instructor enrolled you in a batch on SkillBridge.',
        details=(('Instructor', instructor_name), ('OJT batch', batch_name)),
        note=f'{sign_in} Complete the skills assessment assigned to your batch, then view your skill profile and matches.',
        action_label='Sign in to SkillBridge', action_url=f'{frontend_url.rstrip("/")}/login',
    )
