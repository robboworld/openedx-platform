# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (unenroll survey). See NOTICE at repository root.

"""Application configuration for the unenroll survey."""

from django.apps import AppConfig


class RobboUnenrollConfig(AppConfig):
    """Why learners leave a course: the survey shown when they cancel the enrollment in «Мои курсы»."""

    name = 'lms.djangoapps.robbo_unenroll'
    label = 'robbo_unenroll'
    verbose_name = 'Robbo Unenroll Survey'
    default_auto_field = 'django.db.models.BigAutoField'
