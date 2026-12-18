# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Regression tests for event notification deduplication."""

from django.test import TestCase

from common.djangoapps.student.tests.factories import UserFactory
from openedx.core.djangoapps.notifications.models import Notification
from openedx.core.djangoapps.notifications.robbo_events import already_sent


class NotificationMarkTest(TestCase):
    """Match the scalar mark in a JSON object on both SQLite and MySQL."""

    def test_exact_mark_for_recipient_and_type(self):
        user = UserFactory.create()
        kind = 'learner_certificate_issued'
        mark = 'certificate:course-v1:Example+Demo+2026'
        Notification.objects.create(
            user=user, app_name='learning', notification_type=kind,
            content_context={'mark': mark, 'course_name': 'Demo'},
        )
        self.assertTrue(already_sent(user.pk, kind, mark))
        self.assertFalse(already_sent(user.pk, kind, mark + 'A'))
        self.assertFalse(already_sent(user.pk, 'learner_certificate_offer', mark))
        self.assertFalse(already_sent(UserFactory.create().pk, kind, mark))
