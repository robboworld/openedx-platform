# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Access checks for anonymous contributions on the Learners tab."""
from types import SimpleNamespace
from unittest import TestCase, mock

from opaque_keys.edx.keys import CourseKey

from lms.djangoapps.discussion.rest_api import activity_counts
from openedx.core.djangoapps.django_comment_common.comment_client import user


class ActivityPrivacyTest(TestCase):
    """Only the account owner and active global staff can use private activity."""

    def test_activity_visibility(self):
        course = CourseKey.from_string("course-v1:Test+Privacy+2026")
        target = user.User(id=1, course_id=course)
        for pk, staff, admin, active, allowed in (
            (1, False, False, True, True),
            (2, False, False, True, False),
            (2, True, False, True, True),
            (2, False, True, True, True),
            (1, True, True, False, False),
        ):
            viewer = SimpleNamespace(pk=pk, is_staff=staff, is_superuser=admin, is_active=active)
            with self.subTest(viewer=viewer), mock.patch.object(
                user, "_private_activity", return_value={}
            ) as private, mock.patch.object(user.forum_api, "get_user_active_threads", return_value={}) as public:
                target.active_threads({"user_id": 1}, viewer=viewer)
                self.assertEqual(private.called, allowed)
                self.assertEqual(public.called, not allowed)

    def test_counts_are_private_and_public_rows_are_unchanged(self):
        rows = [dict(username=name, threads=1, responses=0, replies=0) for name in ("owner", "peer")]
        viewer = SimpleNamespace(pk=7, username="owner", is_active=True, is_staff=False, is_superuser=False)
        with mock.patch.object(activity_counts, "_anonymous_counts") as counts:
            counts.return_value = [(7, "threads", 2), (7, "responses", 1), (7, "replies", 1)]
            result = activity_counts.visible_activity(rows, viewer, "course")
            counts.assert_called_once_with("course", [7])
            self.assertEqual(result[0], dict(username="owner", threads=3, responses=1, replies=1))
            self.assertEqual(result[1], rows[1])
            self.assertEqual(rows[0], dict(username="owner", threads=1, responses=0, replies=0))
            counts.reset_mock()
            self.assertEqual(activity_counts.visible_activity(rows[1:], viewer, "course"), rows[1:])
            counts.assert_not_called()
