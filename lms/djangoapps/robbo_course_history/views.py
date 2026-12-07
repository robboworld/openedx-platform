# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (course history). See NOTICE at repository root.
"""
The course history page: ``/robbo/course-history/<course>/`` for one course, ``/robbo/course-history/``
for all of them. Platform staff and superusers only; for everyone else the page does not exist (404).
"""

from datetime import datetime, time

from django.conf import settings
from django.contrib import admin
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET
from opaque_keys import InvalidKeyError
from opaque_keys.edx.keys import CourseKey

from openedx.core.djangoapps.content.course_overviews.models import CourseOverview

from . import display
from .actions import DISPLAY_TZ
from .models import CourseAction

PAGE_SIZE = 50
TAB_ROWS = 15


def can_view(user):
    return bool(user and user.is_authenticated and (user.is_staff or user.is_superuser))


def _require_staff(request):
    if not can_view(request.user):
        raise Http404  # the page does not exist for everyone else


def _actions():
    return CourseAction.objects.select_related('user__profile', 'target_user__profile')


def _day(value, end=False):
    try:
        day = datetime.strptime(value, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None
    return datetime.combine(day, time.max if end else time.min, tzinfo=DISPLAY_TZ)


def _filter(actions, params, all_courses):
    """Filters of the page: section, person (who acted or whom it concerned), days, course."""
    filters = {key: (params.get(key) or '').strip() for key in ('category', 'person', 'from', 'to', 'course')}
    if filters['category'] in dict(CourseAction.CATEGORIES):
        actions = actions.filter(category=filters['category'])
    else:
        filters['category'] = ''
    person = filters['person']
    if person:
        actions = actions.filter(
            Q(user__username=person) | Q(user__email__iexact=person)
            | Q(target_user__username=person) | Q(target_user__email__iexact=person)
            | Q(details__identifiers__icontains=person)
        )
    since, until = _day(filters['from']), _day(filters['to'], end=True)
    if since:
        actions = actions.filter(updated__gte=since)
    if until:
        actions = actions.filter(updated__lte=until)
    if all_courses and filters['course']:
        actions = actions.filter(course_key__icontains=filters['course'])
    return actions, filters


def _course_links(course_key):
    return {
        'studio_url': f'//{settings.CMS_BASE}/course/{course_key}',
        'dashboard_url': reverse('instructor_dashboard', kwargs={'course_id': str(course_key)}),
    }


@login_required
@require_GET
def history(request, course_id=None):
    _require_staff(request)
    course_key = None
    if course_id:
        try:
            course_key = CourseKey.from_string(course_id)
        except InvalidKeyError as error:
            raise Http404 from error
    actions = _actions()
    if course_key is not None:
        actions = actions.filter(course_key=course_key)
    actions, filters = _filter(actions, request.GET, all_courses=course_key is None)
    page = Paginator(actions, PAGE_SIZE).get_page(request.GET.get('page'))
    query = request.GET.copy()
    query.pop('page', None)
    course_name = None
    if course_key is not None:
        course_name = CourseOverview.objects.filter(id=course_key).values_list('display_name', flat=True).first()
    title = f'История курса «{course_name}»' if course_name else ('История курса' if course_key else 'История курсов')
    with timezone.override(DISPLAY_TZ):
        return render(request, 'robbo_course_history/history.html', {
            **admin.site.each_context(request),
            # The admin sidebar would list models this page has nothing to do with.
            'is_nav_sidebar_enabled': False,
            'title': title,
            'course_key': str(course_key) if course_key else '',
            'show_course': course_key is None,
            'course_exists': course_name is not None,
            'all_url': reverse('robbo_course_history:all'),
            'categories': CourseAction.CATEGORIES,
            'filters': filters,
            'page': page,
            'rows': display.rows(page.object_list),
            'query': query.urlencode(),
            'filtered': any(filters.values()),
            **(_course_links(course_key) if course_key and course_name else {}),
        })


def dashboard_section(request, course_key):
    """
    The «История курса» tab of the instructor dashboard, for platform staff and superusers: the latest
    actions and a link to the page with filters. ``None`` for everyone else.
    """
    if not can_view(request.user):
        return None
    actions = list(_actions().filter(course_key=course_key)[:TAB_ROWS])
    with timezone.override(DISPLAY_TZ):
        html = render_to_string('robbo_course_history/_tab.html', {
            'rows': display.rows(actions),
            'full_url': reverse('robbo_course_history:course', kwargs={'course_id': str(course_key)}),
            'tab_rows': TAB_ROWS,
        }, request=request)
    return {
        'section_key': 'robbo_course_history',
        'section_display_name': 'История курса',
        'robbo_html': html,
    }
