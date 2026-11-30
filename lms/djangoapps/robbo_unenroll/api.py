# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (unenroll survey). See NOTICE at repository root.

"""
Saves an answer of the unenroll survey.

A plain Django view on the LMS session, like ``change_enrollment`` the dashboard calls next to it.
"""

from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from opaque_keys import InvalidKeyError
from opaque_keys.edx.keys import CourseKey

from common.djangoapps.student.models import CourseEnrollment

from .models import UnenrollAnswer

REASONS = {reason for reason, _label in UnenrollAnswer.REASONS}
# Rows keep no learner, so a repeated answer (enroll, leave, enroll, leave) is stopped here.
REPEAT_PAUSE_SECONDS = 24 * 60 * 60


@never_cache
@require_POST
def save_answer(request):
    """POST ``course_id`` and ``reason``; answers of learners who were never enrolled are refused."""
    user = request.user
    if not user.is_authenticated:
        return JsonResponse({'error': 'authentication required'}, status=401)
    reason = request.POST.get('reason')
    if reason not in REASONS:
        return JsonResponse({'error': 'unknown reason'}, status=400)
    try:
        course_key = CourseKey.from_string(request.POST.get('course_id') or '')
    except InvalidKeyError:
        return JsonResponse({'error': 'invalid course_id'}, status=400)
    # The enrollment may be already cancelled: the dashboard sends both requests at once.
    if not CourseEnrollment.objects.filter(user=user, course_id=course_key).exists():
        return JsonResponse({'error': 'not enrolled'}, status=403)
    if not cache.add(f'robbo_unenroll.answered.{user.id}.{course_key}', 1, REPEAT_PAUSE_SECONDS):
        return JsonResponse({'saved': False})
    UnenrollAnswer.objects.create(course_id=course_key, reason=reason)
    return JsonResponse({'saved': True})
