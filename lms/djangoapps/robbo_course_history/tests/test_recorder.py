# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (course history). See NOTICE at repository root.
"""Tests for writing the course history: merging repeats of an edit, keeping staff actions apart."""

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from opaque_keys.edx.keys import CourseKey

from common.djangoapps.student.tests.factories import UserFactory
from lms.djangoapps.robbo_course_history.models import CourseAction
from lms.djangoapps.robbo_course_history.recorder import MERGE_WINDOW, Entry, merge_details, record

COURSE = CourseKey.from_string('course-v1:Robbo+History+2026')


def edit(merge=True, object_key='block-1', changes=None):
    return Entry(
        course_key=COURSE, category=CourseAction.CONTENT, action='block.settings', label='Правка настроек',
        object_key=object_key, object_label='блок «Урок»', merge=merge,
        details={'changes': changes or [{'name': 'due', 'label': 'Срок сдачи', 'old': '—', 'new': '01.02'}]},
    )


class MergeDetailsTest(TestCase):
    """merge_details: the first old value and the last new one per field."""

    def test_changes_keep_first_old_and_last_new(self):
        merged = merge_details(
            {'changes': [{'name': 'due', 'label': 'Срок', 'old': 'A', 'new': 'B'}]},
            {'changes': [{'name': 'due', 'label': 'Срок', 'old': 'B', 'new': 'C'},
                         {'name': 'start', 'label': 'Начало', 'old': '1', 'new': '2'}]},
        )
        assert merged['changes'] == [
            {'name': 'due', 'label': 'Срок', 'old': 'A', 'new': 'C'},
            {'name': 'start', 'label': 'Начало', 'old': '1', 'new': '2'},
        ]

    def test_lists_are_joined_without_repeats(self):
        assert merge_details({'fields': ['a', 'b']}, {'fields': ['b', 'c']}) == {'fields': ['a', 'b', 'c']}


class RecordTest(TestCase):
    """record(): one row per action, repeats of an edit within MERGE_WINDOW go to the same row."""

    def setUp(self):
        super().setUp()
        self.user = UserFactory.create()

    def test_repeats_within_window_merge(self):
        first = record(edit(), user=self.user, source='cms')
        record(edit(changes=[{'name': 'due', 'label': 'Срок сдачи', 'old': '01.02', 'new': '03.02'}]),
               user=self.user, source='cms')
        assert CourseAction.objects.count() == 1
        row = CourseAction.objects.get(pk=first.pk)
        assert row.count == 2
        assert row.details['changes'][0]['old'] == '—'
        assert row.details['changes'][0]['new'] == '03.02'

    def test_other_object_or_person_is_a_new_row(self):
        record(edit(), user=self.user, source='cms')
        record(edit(object_key='block-2'), user=self.user, source='cms')
        record(edit(), user=UserFactory.create(), source='cms')
        assert CourseAction.objects.count() == 3

    def test_after_window_is_a_new_row(self):
        first = record(edit(), user=self.user, source='cms')
        CourseAction.objects.filter(pk=first.pk).update(updated=timezone.now() - MERGE_WINDOW - timedelta(seconds=1))
        record(edit(), user=self.user, source='cms')
        assert CourseAction.objects.count() == 2

    def test_staff_actions_are_never_merged(self):
        record(edit(merge=False), user=self.user, source='lms')
        record(edit(merge=False), user=self.user, source='lms')
        assert CourseAction.objects.count() == 2

    def test_long_values_are_cut_to_the_columns(self):
        entry = edit()
        entry.object_label = 'x' * 1000
        row = record(entry, user=self.user, source='cms')
        assert len(CourseAction.objects.get(pk=row.pk).object_label) == 255
