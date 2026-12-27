# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Independent practice of completed, plain single-choice course problems."""

import hashlib
import json
import random
from functools import lru_cache
from pathlib import Path
from xml.etree.ElementTree import ParseError

from completion.models import BlockCompletion
from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe
from opaque_keys import InvalidKeyError
from opaque_keys.edx.keys import UsageKey

from common.djangoapps.edxmako.shortcuts import render_to_response
from common.djangoapps.student.models import CourseEnrollment
from lms.djangoapps.courseware.access import has_access
from lms.djangoapps.courseware.courses import get_course_with_access
from lms.djangoapps.courseware.exceptions import CourseAccessRedirect
from openedx.core.djangoapps.user_api.models import UserPreference
from xmodule.modulestore import ModuleStoreEnum
from xmodule.modulestore.django import modulestore
from xmodule.modulestore.exceptions import ItemNotFoundError

PREFERENCE_KEY = 'robbo_practice_cycle'
WIDGET_PATH = Path(__file__).with_name('robbo_practice_widget.js')


def _completed_problem_keys(user):
    course_keys = CourseEnrollment.objects.filter(user=user, is_active=True).values_list('course_id', flat=True)
    completed = BlockCompletion.objects.filter(
        user=user, context_key__in=course_keys, completion__gte=1,
    ).values_list('context_key', 'block_key')
    return {str(key.map_into_course(course_key)) for course_key, key in completed if key.block_type == 'problem'}


def _plain_text(element):
    """Only text and simple formatting, no media, code or feedback markup."""
    if element is None or any(
        item.tag not in ('label', 'p', 'choice', 'span', 'strong', 'em', 'b', 'i', 'u', 'br', 'sub', 'sup')
        for item in element.iter()
    ):
        return ''
    return ' '.join(''.join(element.itertext()).split())


def _read_question(user, raw_key):
    """Read an accessible published ungraded MCQ without rendering or changing its XBlock state."""
    try:
        key = UsageKey.from_string(raw_key)
        course = get_course_with_access(user, 'load', key.course_key, check_if_enrolled=True)
        store = modulestore()
        with store.branch_setting(ModuleStoreEnum.Branch.published_only, key.course_key):
            block = store.get_item(key)
            if block.graded or not has_access(user, 'load', block, key.course_key):
                return None
            ancestor = block.get_parent()
            while ancestor is not None:
                if (getattr(ancestor, 'is_time_limited', False) or getattr(ancestor, 'is_proctored_enabled', False)
                        or getattr(ancestor, 'graded', False) or not has_access(user, 'load', ancestor, key.course_key)):
                    return None
                if ancestor.location.block_type == 'sequential':
                    break
                ancestor = ancestor.get_parent()
            xml = fromstring(block.data)
    except (InvalidKeyError, ItemNotFoundError, CourseAccessRedirect, Http404, ParseError,
            DefusedXmlException, TypeError):
        return None

    responses = [item for item in xml.iter() if item.tag.endswith('response')]
    if len(responses) != 1 or responses[0].tag != 'multiplechoiceresponse':
        return None
    if xml.find('.//script') is not None or xml.find('.//img') is not None or xml.find('.//answerpool') is not None:
        return None
    response = responses[0]
    groups = response.findall('choicegroup')
    if len(groups) != 1:
        return None
    choices = groups[0].findall('choice')
    texts = [_plain_text(choice) for choice in choices]
    correct = [i for i, choice in enumerate(choices) if choice.get('correct') == 'true']
    if (len(texts) < 2 or not all(texts) or len(correct) != 1
            or any(choice.get('correct') not in ('true', 'false') for choice in choices)):
        return None
    prompt = _plain_text(response.find('label')) or _plain_text(response.find('p')) or _plain_text(xml.find('p'))
    if not prompt:
        return None
    version = hashlib.sha256(json.dumps([prompt, texts, correct[0]], ensure_ascii=False).encode()).hexdigest()
    return {'key': raw_key, 'prompt': prompt, 'choices': texts, 'correct': correct[0],
            'course': str(course.display_name), 'version': version}


def _load_state(raw, pool):
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    seen = data.get('seen', [])
    current = data.get('current')
    return {
        'seen': sorted({key for key in seen if isinstance(key, str) and key in pool}) if isinstance(seen, list) else [],
        'current': current if isinstance(current, str) and current in pool else None,
        'version': data.get('version'),
        'answer': data.get('answer') if type(data.get('answer')) is int else None,
    }


def _pick_next(pool, state, read_question):
    """No repeats within a round, and no identical adjacent questions between rounds."""
    previous = state['current']
    seen = set(state['seen'])
    rounds = [(pool - seen, seen), (pool - {previous}, set()), (pool & {previous}, set())]
    for candidates, round_seen in rounds:
        order = list(candidates)
        random.shuffle(order)
        for key in order:
            question = read_question(key)
            if question:
                state.update(current=key, seen=sorted(round_seen | {key}), version=question['version'], answer=None)
                return question
    state.update(current=None, version=None, seen=[], answer=None)
    return None


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def practice(request):
    user = request.user
    if not user.is_active:
        raise Http404
    pool = _completed_problem_keys(user)
    read_question = lru_cache(maxsize=None)(lambda key: _read_question(user, key))

    with transaction.atomic():
        preference, _ = UserPreference.objects.select_for_update().get_or_create(
            user=user, key=PREFERENCE_KEY, defaults={'value': '{}'},
        )
        state = _load_state(preference.value, pool)
        question = read_question(state['current']) if state['current'] else None
        if question is None:
            question = _pick_next(pool, state, read_question)
        elif state['version'] != question['version']:
            state.update(version=question['version'], answer=None)
        elif state['answer'] is not None and not 0 <= state['answer'] < len(question['choices']):
            state['answer'] = None

        if (request.method == 'POST' and question and request.POST.get('question') == question['key']
                and request.POST.get('version') == question['version']):
            action = request.POST.get('action')
            if action == 'answer' and state['answer'] is None:
                try:
                    answer = int(request.POST.get('answer', ''))
                except ValueError:
                    answer = -1
                if 0 <= answer < len(question['choices']):
                    state['answer'] = answer
            elif action == 'next' and state['answer'] is not None:
                question = _pick_next(pool, state, read_question)

        saved = json.dumps(state, ensure_ascii=False, separators=(',', ':'))
        if saved != preference.value:
            preference.value = saved
            preference.save(update_fields=['value'])

    if request.method == 'POST':
        return redirect('robbo_practice')

    answer = state['answer']
    return render_to_response('courseware/robbo_practice.html', {
        'question': {key: value for key, value in question.items() if key != 'correct'} if question else None,
        'answer': answer,
        'is_correct': answer == question['correct'] if question and answer is not None else None,
        'correct_text': question['choices'][question['correct']] if question and answer is not None else '',
        'dashboard_url': reverse('dashboard'),
    }, request=request)


@require_safe
def widget(request):
    response = HttpResponse(WIDGET_PATH.read_text(encoding='utf-8'), content_type='text/javascript; charset=utf-8')
    response['Cache-Control'] = 'public, max-age=600'
    return response
