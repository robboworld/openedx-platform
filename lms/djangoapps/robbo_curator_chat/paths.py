# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (curator chat). See NOTICE at repository root.
"""Addresses of the curator chat pages (also used in notifications)."""

from django.urls import reverse


def learner_path(course_key):
    return reverse('robbo_curator_chat:learner', kwargs={'course_id': str(course_key)})


def thread_path(thread):
    return reverse('robbo_curator_chat:thread', kwargs={'course_id': str(thread.course_key), 'thread_id': thread.id})
