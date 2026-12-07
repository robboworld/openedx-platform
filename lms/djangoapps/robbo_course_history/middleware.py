# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (course history). See NOTICE at repository root.
"""
Writing the course history from requests, in the LMS and in Studio.

Before the view: the action catalog (actions.py) decides whether a POST, PUT, PATCH or DELETE is
an action on a course and may take a snapshot (old settings, the name of a block being deleted).
After a successful answer (below 400) of a signed-in person, its lines go to the history. A failed
request changed nothing and is not written. Any error here is logged and the request goes on.
"""

import logging

from django.conf import settings
from django.utils.deprecation import MiddlewareMixin

from . import actions, recorder

log = logging.getLogger(__name__)

MUTATING_METHODS = {'POST', 'PUT', 'PATCH', 'DELETE'}
REQUEST_ATTRIBUTE = '_robbo_course_history_call'


def service():
    return 'cms' if settings.ROOT_URLCONF.startswith('cms') else 'lms'


class CourseHistoryMiddleware(MiddlewareMixin):
    """Writes actions on courses to ``CourseAction``; must come after the authentication middleware."""

    def process_view(self, request, view_func, view_args, view_kwargs):  # pylint: disable=unused-argument
        if request.method not in MUTATING_METHODS:
            return None
        try:
            call = actions.match(request, service(), view_kwargs)
            if call is not None:
                call.prepare()
                setattr(request, REQUEST_ATTRIBUTE, call)
        except Exception:  # pylint: disable=broad-except
            log.exception('robbo_course_history: could not read %s %s', request.method, request.path)
        return None

    def process_response(self, request, response):
        call = getattr(request, REQUEST_ATTRIBUTE, None)
        if call is None or response.status_code >= 400:
            return response
        # Read now, not before the view: DRF puts the user of a JWT request here while it runs.
        user = getattr(request, 'user', None)
        if user is None or not user.is_authenticated:
            return response
        try:
            for entry in call.describe(response):
                recorder.record(entry, user=user, source=call.service)
        except Exception:  # pylint: disable=broad-except
            log.exception('robbo_course_history: could not record %s %s', request.method, request.path)
        return response
