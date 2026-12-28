# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""LMS registration."""

from django.apps import AppConfig


class RobboHiringConfig(AppConfig):
    name = 'lms.djangoapps.robbo_hiring'
    verbose_name = 'Подбор педагогов РОББО'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        from django.db.models.signals import post_save

        from .signals import capture_assignment

        post_save.connect(
            capture_assignment, sender='course_groups.CohortMembership', dispatch_uid='robbo_hiring.assignment',
        )
