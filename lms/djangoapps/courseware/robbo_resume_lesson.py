# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Remember the last successfully opened lesson across a learner's courses."""

import logging
from pathlib import Path

from django.db import DatabaseError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from opaque_keys import InvalidKeyError
from opaque_keys.edx.keys import UsageKey

from common.djangoapps.student.models import CourseEnrollment
from lms.djangoapps.courseware.access import has_access
from lms.djangoapps.courseware.courses import get_course_with_access
from lms.djangoapps.courseware.exceptions import CourseAccessRedirect
from openedx.core.djangoapps.user_api.models import UserPreference
from xmodule.modulestore import ModuleStoreEnum
from xmodule.modulestore.django import modulestore
from xmodule.modulestore.exceptions import ItemNotFoundError

log = logging.getLogger(__name__)
PREFERENCE_KEY = 'robbo_last_lesson'
WIDGET_PATH = Path(__file__).with_name('robbo_resume_lesson_widget.js')


def remember_lesson(user, block):
    """Store the unit key, even when re-opening an already visited unit."""
    key = block.location
    if not (user.is_authenticated and user.is_active and key.block_type == 'vertical'):
        return
    if not CourseEnrollment.is_enrolled(user, key.course_key) or not has_access(user, 'load', block, key.course_key):
        return
    try:
        if UserPreference.get_value(user, PREFERENCE_KEY) != str(key):
            UserPreference.objects.update_or_create(
                user=user, key=PREFERENCE_KEY, defaults={'value': str(key)},
            )
    except DatabaseError:
        # A convenience feature must not prevent the student from reading a lesson.
        log.warning('Could not remember the last lesson', exc_info=True)


def last_lesson_url(user):
    """Return a validated LMS jump link for the current learner, if still available."""
    if not (user.is_authenticated and user.is_active):
        return None
    stored_key = UserPreference.get_value(user, PREFERENCE_KEY)
    if not stored_key:
        return None
    try:
        key = UsageKey.from_string(stored_key)
        if key.block_type != 'vertical' or not CourseEnrollment.is_enrolled(user, key.course_key):
            return None
        get_course_with_access(user, 'load', key.course_key, check_if_enrolled=True)
        store = modulestore()
        with store.branch_setting(ModuleStoreEnum.Branch.published_only, key.course_key):
            block = store.get_item(key)
            if not has_access(user, 'load', block, key.course_key):
                return None
    except (InvalidKeyError, ItemNotFoundError, CourseAccessRedirect, Http404):
        return None
    return reverse('jump_to', kwargs={'course_id': key.course_key, 'location': key})


@require_safe
@never_cache
def status(request):
    """Only expose the current user's available resume destination."""
    return JsonResponse({'url': last_lesson_url(request.user)})


@require_safe
@never_cache
def continue_lesson(request):
    """Resolve the most recent destination at click time, including another tab."""
    return redirect(last_lesson_url(request.user) or reverse('courses'))


@require_safe
def widget(request):
    response = HttpResponse(WIDGET_PATH.read_text(encoding='utf-8'), content_type='text/javascript; charset=utf-8')
    response['Cache-Control'] = 'public, max-age=600'
    return response
