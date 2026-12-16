# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (curator chat). See NOTICE at repository root.
"""Application configuration of the curator chat."""

from django.apps import AppConfig


class RobboCuratorChatConfig(AppConfig):
    """
    «Вопрос куратору»: a learner writes to the curators of a course, one conversation per learner and
    course, a message may point to a block of the course. Curators answer in the instructor dashboard.
    """

    name = 'lms.djangoapps.robbo_curator_chat'
    label = 'robbo_curator_chat'
    verbose_name = 'Robbo Curator Chat'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        from . import signals  # noqa: F401  pylint: disable=unused-import,import-outside-toplevel
