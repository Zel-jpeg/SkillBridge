"""Synthetic checks for transaction-pooled deadline scans and worker recovery."""
from datetime import timedelta
from io import StringIO
import os
from pathlib import Path
import runpy
from unittest.mock import patch

from django.core.management import call_command
from django.db import OperationalError, connection
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.utils import timezone
from psycopg2.errors import InvalidCursorName

from .management.commands import process_email_outbox as worker
from .models import Assessment, Batch, BatchEnrollment, EmailDispatchControl, User, UserNotification


class EmailWorkerTests(SimpleTestCase):
    def test_transaction_pool_disables_named_cursors_only_on_pool_port(self):
        settings_file = Path(__file__).resolve().parents[1] / 'core' / 'settings.py'
        for port, expected in [('6543', True), ('5432', False)]:
            with self.subTest(port=port), patch.dict(os.environ, DB_PORT=port, PYTHON_DOTENV_DISABLED='1'):
                database = runpy.run_path(str(settings_file))['DATABASES']['default']
                self.assertEqual(database.get('DISABLE_SERVER_SIDE_CURSORS', False), expected)

    def test_failed_reminder_scan_still_processes_email(self):
        # Fetch errors are Django-wrapped. Closing a missing cursor can raise
        # the original driver exception outside Django's exception wrapper.
        for error in (OperationalError(), InvalidCursorName()):
            with (self.subTest(error=type(error).__name__),
                  patch.object(worker, 'email_storage_ready', return_value=True),
                  patch.object(worker, 'close_old_connections'),
                  patch.object(worker, 'call_command', side_effect=error) as scan,
                  patch.object(worker, 'process_one', side_effect=[1, 0]) as process,
                  patch.object(connection, 'close') as close,
                  self.assertLogs(worker.logger, level='WARNING')):
                output = StringIO()
                call_command('process_email_outbox', once=True, stdout=output)
                scan.assert_called_once_with('notify_assessment_deadlines')
                close.assert_called_once_with()
                self.assertEqual(process.call_count, 2)
                self.assertIn('Processed 1 saved email jobs.', output.getvalue())


class WorkerRecoveryTests(TransactionTestCase):
    def test_worker_reconnects_and_retries_scan_after_one_minute(self):
        # Drive three real outbox polls with an empty queue and a simulated clock.
        # The first scan fails, the second poll is too early, the third retries.
        with (patch.object(worker, 'time') as clock,
              patch.object(worker, 'call_command', side_effect=[InvalidCursorName(), None]) as scan,
              patch.object(worker, 'process_one', wraps=worker.process_one) as process,
              self.assertLogs(worker.logger, level='WARNING') as logs):
            clock.monotonic.side_effect = [0, 0, 5, 60, 60]
            clock.sleep.side_effect = [None, None, KeyboardInterrupt()]
            call_command('process_email_outbox', stdout=StringIO())
        self.assertEqual(scan.call_count, 2)
        self.assertEqual(process.call_count, 3)
        self.assertIn('InvalidCursorName', logs.output[0])
        control = EmailDispatchControl.objects.get(pk=1)
        self.assertIsNotNone(control.heartbeat_at)
        self.assertIsNone(control.lease_token)


class DeadlineScanTests(TestCase):
    def test_deadline_scan_needs_no_named_cursor_and_does_not_repeat_delivery(self):
        instructor = User.objects.create(email='staff@example.invalid', role='instructor', is_approved=True)
        student = User.objects.create(email='student@example.invalid', role='student', is_approved=True)
        batch = Batch.objects.create(name='Worker test', instructor=instructor)
        BatchEnrollment.objects.create(student=student, batch=batch)
        for hours in (10, 35, 60, 80):
            Assessment.objects.create(
                batch=batch, created_by=instructor, title=f'Due in {hours} hours',
                due_at=timezone.now() + timedelta(hours=hours), is_required=True, publication_status='published',
            )
        with (patch('api.management.commands.notify_assessment_deadlines.SCAN_BATCH_SIZE', 2),
              patch.object(connection, 'chunked_cursor', side_effect=AssertionError('Unexpected named cursor'))):
            call_command('notify_assessment_deadlines')
            call_command('notify_assessment_deadlines')
        self.assertCountEqual(
            UserNotification.objects.filter(recipient=student).values_list('title', flat=True),
            [f'Required assessment due within {hours} hours' for hours in (24, 48, 72)],
        )
