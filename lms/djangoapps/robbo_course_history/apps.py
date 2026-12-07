# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (course history). See NOTICE at repository root.
"""Application configuration of the course history."""

from django.apps import AppConfig


class RobboCourseHistoryConfig(AppConfig):
    """
    Course history: actions of people on a course. Installed in the LMS and in Studio (one table in
    the shared database); written by ``middleware.CourseHistoryMiddleware``, read on the LMS page.
    """

    name = 'lms.djangoapps.robbo_course_history'
    label = 'robbo_course_history'
    verbose_name = 'Robbo Course History'
    default_auto_field = 'django.db.models.BigAutoField'
