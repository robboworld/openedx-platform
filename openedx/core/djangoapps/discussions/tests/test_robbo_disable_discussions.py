# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Integration tests for the reversible course discussions command."""

from io import StringIO
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from opaque_keys.edx.keys import CourseKey
from openedx_events.learning.data import CourseDiscussionConfigurationData

from openedx.core.djangoapps.content.course_overviews.models import CourseOverview
from openedx.core.djangoapps.discussions.handlers import update_course_discussion_config
from openedx.core.djangoapps.discussions.models import DiscussionsConfiguration, PostingRestriction
from openedx.core.djangoapps.discussions.plugins import DiscussionCourseApp


class DisableDiscussionsTest(TestCase):
    """Only existing, enabled courses should enter a batch."""

    def setUp(self):
        super().setUp()
        keys = [CourseKey.from_string(f'course-v1:ROBBO+test+{uuid4().hex}') for _ in range(5)]
        self.first, self.second, self.off, self.new, self.orphan = keys
        for key in keys[:-1]:
            CourseOverview.objects.create(
                id=key, _location=key.make_usage_key('course', 'course'), version=CourseOverview.VERSION,
                _pre_requisite_courses_json='[]',
            )
        for key in (self.first, self.second, self.off, self.orphan):
            DiscussionsConfiguration.objects.create(
                context_key=key, enabled=key != self.off, provider_type='openedx',
                posting_restrictions=PostingRestriction.SCHEDULED, enable_graded_units=True,
            )

    @staticmethod
    def run_command(*args):
        output = StringIO()
        call_command('robbo_disable_discussions', *args, stdout=output)
        return output.getvalue().strip().split()[-1]

    def test_preview_and_restore(self):
        self.run_command()
        self.assertTrue(DiscussionCourseApp.is_enabled(self.first))
        batch = self.run_command('--apply')
        self.assertFalse(DiscussionCourseApp.is_enabled(self.first))
        self.assertFalse(DiscussionCourseApp.is_enabled(self.second))
        self.assertTrue(DiscussionCourseApp.is_enabled(self.orphan))
        self.assertFalse(DiscussionsConfiguration.objects.filter(context_key=self.new).exists())
        self.run_command('--apply')
        self.run_command('--restore', batch)
        self.assertFalse(DiscussionCourseApp.is_enabled(self.first))
        self.run_command('--restore', batch, '--apply')
        self.assertFalse(DiscussionCourseApp.is_enabled(self.off))
        for key in (self.first, self.second):
            config = DiscussionsConfiguration.get(key)
            self.assertTrue(config.enabled)
            self.assertTrue(config.enable_graded_units)
            self.assertEqual(config.posting_restrictions, PostingRestriction.SCHEDULED)

    def test_keep_one(self):
        self.run_command('--keep-course', str(self.first), '--apply')
        self.assertTrue(DiscussionCourseApp.is_enabled(self.first))
        self.assertFalse(DiscussionCourseApp.is_enabled(self.second))

    def test_invalid_exception_aborts(self):
        for key in ('invalid', self.orphan, self.off, self.new):
            with self.assertRaises(CommandError):
                self.run_command('--keep-course', str(key), '--apply')
        self.assertTrue(DiscussionCourseApp.is_enabled(self.first))

    def test_abort_restore_after_edit(self):
        batch = self.run_command('--apply')
        config = DiscussionsConfiguration.get(self.second)
        config.enable_graded_units = False
        config.save()
        with self.assertRaises(CommandError):
            self.run_command('--restore', batch, '--apply')
        self.assertFalse(DiscussionCourseApp.is_enabled(self.first))
        self.assertFalse(DiscussionCourseApp.is_enabled(self.second))

    def test_missing_history_rolls_back(self):
        with self.settings(SIMPLE_HISTORY_ENABLED=False), self.assertRaises(CommandError):
            self.run_command('--apply')
        self.assertTrue(DiscussionCourseApp.is_enabled(self.first))

    def test_new_course_and_manual_opt_in(self):
        self.assertFalse(DiscussionCourseApp.is_enabled(self.new))
        event = CourseDiscussionConfigurationData(course_key=self.new, provider_type='openedx')
        update_course_discussion_config(event)
        self.assertFalse(DiscussionCourseApp.is_enabled(self.new))
        DiscussionCourseApp.set_enabled(self.new, True, user=None)
        update_course_discussion_config(event)
        self.assertTrue(DiscussionCourseApp.is_enabled(self.new))
