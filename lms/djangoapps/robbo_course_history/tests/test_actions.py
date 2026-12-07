# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (course history). See NOTICE at repository root.
"""Tests for the action catalog: how values read, which LMS requests are actions on a course."""

from datetime import datetime, timezone

import ddt
from django.test import RequestFactory, TestCase
from django.urls import resolve

from lms.djangoapps.robbo_course_history import actions
from lms.djangoapps.robbo_course_history.display import detail_lines
from openedx.core.djangolib.testing.utils import skip_unless_lms

COURSE_ID = 'course-v1:Robbo+History+2026'


@ddt.ddt
class ValuesTest(TestCase):
    """short_value and diff: what the history shows as old → new."""

    @ddt.data(
        (None, '—'),
        ('', '—'),
        (True, 'да'),
        (False, 'нет'),
        ('2027-02-01T09:00:00Z', '01.02.2027 12:00'),  # Moscow time
        (datetime(2027, 2, 1, 9, 0, tzinfo=timezone.utc), '01.02.2027 12:00'),
        (3, '3'),
        ({'Pass': 0.5}, '{"Pass": 0.5}'),
        ('x' * (actions.MAX_VALUE_CHARS + 1), None),
    )
    @ddt.unpack
    def test_short_value(self, value, expected):
        assert actions.short_value(value) == expected

    def test_diff_lists_only_changed_fields(self):
        changes = actions.diff(
            {'title': 'Курс', 'start_date': '2030-01-01T00:00:00Z', 'overview': 'a'},
            {'title': 'Курс', 'start_date': '2027-02-01T09:00:00Z', 'overview': 'b' * 500},
            actions.DETAILS_FIELDS,
        )
        assert changes == [
            {'name': 'overview', 'label': 'Обзор курса', 'long': True},
            {'name': 'start_date', 'label': 'Дата начала', 'old': '01.01.2030 03:00', 'new': '01.02.2027 12:00'},
        ]
        assert detail_lines({'changes': changes}) == [
            'Обзор курса: изменено', 'Дата начала: 01.01.2030 03:00 → 01.02.2027 12:00',
        ]

    def test_identifiers(self):
        assert actions._split_identifiers('a@example.com,\nb ,') == ['a@example.com', 'b']  # pylint: disable=protected-access
        assert actions._split_identifiers(['a', ' ', 'b']) == ['a', 'b']  # pylint: disable=protected-access

    def test_keys(self):
        assert str(actions.course_key_of('block-v1:Robbo+History+2026+type@chapter+block@x')) == COURSE_ID
        assert actions.course_key_of('lib:Robbo:Lib') is None
        assert actions.usage_key_of('lb:Robbo:Lib:html:x') is None
        assert actions.usage_key_of(None) is None


@skip_unless_lms
@ddt.ddt
class MatchTest(TestCase):
    """match(): only the staff actions of the LMS are recorded, never requests of learners."""

    def call(self, path, data=None):
        request = RequestFactory().post(path, data or {})
        request.resolver_match = resolve(path)
        return actions.match(request, 'lms', request.resolver_match.kwargs)

    @ddt.data(
        'students_update_enrollment', 'modify_access', 'reset_student_attempts', 'override_problem_score',
        'calculate_grades_csv', 'send_email',
    )
    def test_instructor_actions_are_matched(self, name):
        assert self.call(f'/courses/{COURSE_ID}/instructor/api/{name}') is not None

    @ddt.data(
        '/api/robbo/v1/unenroll-survey',
        f'/courses/{COURSE_ID}/instructor/api/list_course_role_members',
        f'/courses/{COURSE_ID}/instructor/api/get_student_progress_url',
    )
    def test_other_requests_are_not(self, path):
        assert self.call(path) is None

    def test_learner_answer_is_not_an_action(self):
        path = (f'/courses/{COURSE_ID}/xblock/block-v1:Robbo+History+2026+type@problem+block@p'
                '/handler/xmodule_handler/problem_check')
        call = self.call(path)
        assert call is not None and call.describe(response=None) == []
