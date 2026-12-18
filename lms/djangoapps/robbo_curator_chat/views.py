# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (curator chat). See NOTICE at repository root.
"""
Pages of the curator chat. Plain forms and redirects, no JavaScript needed.

- ``/robbo/curator/<course>/``: the learner's own conversation (course tab «Вопрос куратору»);
  ``?block=<usage key>`` attaches a block of the course to the next message.
- ``/robbo/curator/<course>/thread/<id>/``: a conversation for a curator: answer, close, reopen.
- ``/robbo/curator/<course>/curators/``: saves «Кураторы курса» (POST from the dashboard tab).
- ``dashboard_section``: the «Вопросы учеников» tab of the instructor dashboard.
"""

from zoneinfo import ZoneInfo

from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.db.models import OuterRef, Subquery
from django.http import Http404, HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from opaque_keys import InvalidKeyError
from opaque_keys.edx.keys import CourseKey

from common.djangoapps.edxmako.shortcuts import render_to_response, render_to_string
from common.djangoapps.student.models import CourseEnrollment
from openedx.core.djangoapps.content.course_overviews.models import CourseOverview
from openedx.core.djangoapps.course_groups.models import CohortMembership, CourseUserGroup

from . import access, chat
from .models import MAX_TEXT, CuratorMessage, CuratorThread
from .texts import texts
from .paths import learner_path, thread_path

DISPLAY_TZ = ZoneInfo('Europe/Moscow')
TAB_ROWS = 100
STATES = ('waiting', 'open', 'all')


def _course(course_id):
    try:
        course_key = CourseKey.from_string(course_id)
    except InvalidKeyError as error:
        raise Http404 from error
    overview = CourseOverview.objects.filter(id=course_key).first()
    if overview is None:
        raise Http404
    return course_key, overview


def _when(value):
    return timezone.localtime(value, DISPLAY_TZ).strftime('%d.%m.%Y %H:%M') if value else ''


def _jump_url(course_key, block_key):
    return f'/courses/{course_key}/jump_to/{block_key}' if block_key else ''


def _message_rows(thread, viewer_is_learner):
    t = texts()
    rows = []
    for message in thread.messages.select_related('author__profile'):
        if message.from_curator:
            author = f"{t['curator']} · {access.display_name(message.author)}" if message.author else t['curator']
        else:
            author = t['you'] if viewer_is_learner else access.display_name(thread.learner)
        rows.append({
            'mine': message.from_curator != viewer_is_learner,
            'from_curator': message.from_curator,
            'author': author,
            'text': message.text,
            'removed': not message.text,
            'when': _when(message.created),
            'block_label': message.block_label,
            'block_url': _jump_url(thread.course_key, message.block_key),
        })
    return rows


def _notices(request):
    return [{'error': message.level >= flash.ERROR, 'text': str(message)} for message in flash.get_messages(request)]


def _flash_error(request, error):
    flash.error(request, texts().get(f'err_{error.code}', texts()['err_empty']))


@login_required
@require_http_methods(['GET', 'POST'])
def learner_page(request, course_id):
    """The learner's own conversation with the curators of the course."""
    course_key, overview = _course(course_id)
    t = texts()
    enrolled = CourseEnrollment.is_enrolled(request.user, course_key)
    enabled = access.is_enabled(course_key)
    can_write = enrolled and enabled
    block_id = (request.POST.get('block') if request.method == 'POST' else request.GET.get('block')) or ''
    if request.method == 'POST':
        if not can_write:
            raise Http404
        try:
            chat.ask(course_key, request.user, request.POST.get('text'), block_id)
        except chat.ChatError as error:
            _flash_error(request, error)
            target = learner_path(course_key) + (f'?block={block_id}' if block_id else '')
            return HttpResponseRedirect(target)
        return HttpResponseRedirect(learner_path(course_key) + '#robbo-cc-last')

    thread = chat.thread_for(course_key, request.user)
    rows = _message_rows(thread, viewer_is_learner=True) if thread else []
    if thread:
        chat.mark_seen(thread)
    block = chat.block_info(course_key, block_id) if can_write else None
    return render_to_response('robbo_curator_chat/learner.html', {
        't': t,
        'course_name': overview.display_name_with_default,
        'course_url': f'/courses/{course_key}/course/',
        'enrolled': enrolled,
        'enabled': enabled,
        'rows': rows,
        'closed': bool(thread and thread.closed),
        'post_url': learner_path(course_key),
        'block_key': block[0] if block else '',
        'block_label': block[1] if block else '',
        'block_url': _jump_url(course_key, block[0]) if block else '',
        'detach_url': learner_path(course_key),
        'max_text': MAX_TEXT,
        'notices': _notices(request),
    })


@login_required
@require_http_methods(['GET', 'POST'])
def thread_page(request, course_id, thread_id):
    """A conversation for a curator."""
    course_key, overview = _course(course_id)
    if not access.is_curator(request.user, course_key):
        raise Http404
    thread = CuratorThread.objects.select_related('learner__profile').filter(
        id=thread_id, course_key=course_key,
    ).first()
    if thread is None:
        raise Http404
    t = texts()
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'reply':
            try:
                chat.answer(thread, request.user, request.POST.get('text'))
            except chat.ChatError as error:
                _flash_error(request, error)
                return HttpResponseRedirect(thread_path(thread))
            if request.POST.get('close'):
                chat.set_closed(thread, True)
        elif action in ('close', 'reopen'):
            chat.set_closed(thread, action == 'close')
        return HttpResponseRedirect(thread_path(thread) + '#robbo-cc-last')

    cohort = CohortMembership.objects.filter(
        course_id=course_key, user_id=thread.learner_id,
    ).values_list('course_user_group__name', flat=True).first()
    return render_to_response('robbo_curator_chat/thread.html', {
        't': t,
        'course_name': overview.display_name_with_default,
        'learner_name': access.display_name(thread.learner),
        'learner_username': thread.learner.username,
        'group_name': cohort or '',
        'progress_url': f'/courses/{course_key}/progress/{thread.learner_id}/',
        'rows': _message_rows(thread, viewer_is_learner=False),
        'state': _state(thread),
        'closed': thread.closed,
        'post_url': thread_path(thread),
        'back_url': _dashboard_url(course_key),
        'max_text': MAX_TEXT,
        'notices': _notices(request),
    })


@login_required
@require_POST
def save_curators(request, course_id):
    course_key, _ = _course(course_id)
    if not access.can_manage(request.user, course_key):
        raise Http404
    ids = []
    for value in request.POST.getlist('curator'):
        if value.isdigit():
            ids.append(int(value))
    access.set_curators(course_key, ids, request.user)
    flash.success(request, texts()['saved_curators'])
    return HttpResponseRedirect(_dashboard_url(course_key))


@login_required
@require_POST
def switch(request, course_id):
    """Turns «Вопрос куратору» on or off in the course (POST from the dashboard tab)."""
    course_key, _ = _course(course_id)
    if not access.can_manage(request.user, course_key):
        raise Http404
    enabled = request.POST.get('enabled') == '1'
    access.set_enabled(course_key, enabled, request.user)
    flash.success(request, texts()['switched_on' if enabled else 'switched_off'])
    return HttpResponseRedirect(_dashboard_url(course_key))


def _dashboard_url(course_key):
    return reverse('instructor_dashboard', kwargs={'course_id': str(course_key)}) + '#view-robbo_curator_chat'


def _state(thread):
    if thread.closed:
        return 'closed'
    return 'waiting' if thread.waiting else 'answered'


def _threads(course_key, filters):
    threads = CuratorThread.objects.filter(course_key=course_key).select_related('learner__profile')
    if filters['state'] == 'waiting':
        threads = threads.filter(waiting=True, closed=False)
    elif filters['state'] == 'open':
        threads = threads.filter(closed=False)
    if filters['group'].isdigit():
        members = CohortMembership.objects.filter(
            course_id=course_key, course_user_group_id=int(filters['group']),
        ).values('user_id')
        threads = threads.filter(learner_id__in=members)
    if filters['block']:
        threads = threads.filter(messages__block_key=filters['block']).distinct()
    last = CuratorMessage.objects.filter(thread=OuterRef('pk')).order_by('-created', '-id')
    threads = threads.annotate(
        last_text=Subquery(last.values('text')[:1]),
        last_from_curator=Subquery(last.values('from_curator')[:1]),
    ).order_by('-waiting', '-updated', '-id')
    return threads


def dashboard_section(request, course_key):
    """
    «Вопросы учеников» of the instructor dashboard: for curators (questions) and for those who edit
    the list of curators (the list). ``None`` for the rest of the team.
    """
    user = request.user
    curator, manager = access.is_curator(user, course_key), access.can_manage(user, course_key)
    if not (curator or manager):
        return None
    t = texts()
    filters = {key: (request.GET.get(f'cc_{key}') or '').strip() for key in ('state', 'group', 'block')}
    if filters['state'] not in STATES:
        filters['state'] = 'waiting'
    context = {
        't': t,
        'curator': curator,
        'manager': manager,
        'selected': filters,
        'filtered': filters['state'] != 'waiting' or filters['group'] or filters['block'],
        'dashboard_url': reverse('instructor_dashboard', kwargs={'course_id': str(course_key)}),
        'enabled': access.is_enabled(course_key),
        'switch_url': reverse('robbo_curator_chat:switch', kwargs={'course_id': str(course_key)}),
        'notices': _notices(request),
    }
    if curator:
        threads = list(_threads(course_key, filters)[:TAB_ROWS])
        groups_of = dict(CohortMembership.objects.filter(
            course_id=course_key, user_id__in=[thread.learner_id for thread in threads],
        ).values_list('user_id', 'course_user_group__name'))
        context.update({
            'threads': [{
                'learner_name': access.display_name(thread.learner),
                'learner_username': thread.learner.username,
                'group_name': groups_of.get(thread.learner_id, ''),
                'preview': chat.preview(thread.last_text or ''),
                'last_from_curator': thread.last_from_curator,
                'state': _state(thread),
                'when': _when(thread.updated),
                'url': thread_path(thread),
            } for thread in threads],
            'tab_rows': TAB_ROWS,
            'waiting_count': CuratorThread.objects.filter(course_key=course_key, waiting=True, closed=False).count(),
            'groups': list(CourseUserGroup.objects.filter(
                course_id=course_key, group_type=CourseUserGroup.COHORT,
            ).order_by('name').values_list('id', 'name')),
            'blocks': list(CuratorMessage.objects.filter(
                thread__course_key=course_key,
            ).exclude(block_key='').order_by('block_label').values_list('block_key', 'block_label').distinct()),
        })
    if manager:
        members = access.curator_candidates(course_key, user)
        context.update({
            'members': [{
                'id': member['user'].id,
                'name': access.display_name(member['user']),
                'username': member['user'].username,
                'roles': ', '.join(t[f'role_{role}'] for role in sorted(member['roles'])) or t['role_platform'],
                'checked': member['checked'],
            } for member in members],
            'curators_all': (
                any(member['roles'] for member in members) and not any(member['checked'] for member in members)
            ),
            'save_url': reverse('robbo_curator_chat:curators', kwargs={'course_id': str(course_key)}),
        })
    html = render_to_string('robbo_curator_chat/tab.html', context, request=request)
    title = t['section']
    if curator and context.get('waiting_count'):
        title = f"{title} ({context['waiting_count']})"
    return {
        'section_key': 'robbo_curator_chat',
        'section_display_name': title,
        'robbo_html': html,
    }
