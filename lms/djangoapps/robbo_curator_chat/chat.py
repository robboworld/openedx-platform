# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (curator chat). See NOTICE at repository root.
"""
Conversations: writing, answering, closing, and the notifications they send.

Notifications are not sent per message: the curators hear about a question once, when the
conversation starts waiting for an answer; the learner hears about an answer once until they open
the conversation.
"""

import logging

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from opaque_keys import InvalidKeyError
from opaque_keys.edx.keys import UsageKey

from . import access
from .models import MAX_TEXT, CuratorMessage, CuratorThread

log = logging.getLogger(__name__)

# A learner may send this many messages per course in RATE_WINDOW seconds.
RATE_LIMIT = 20
RATE_WINDOW = 10 * 60
PREVIEW = 120

QUESTION_TYPE = 'curator_question'   # to the curators, app learner_progress
ANSWER_TYPE = 'curator_answer'       # to the learner, app learning


class ChatError(Exception):
    """A message that cannot be sent; ``code`` picks the text shown (texts.py)."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def thread_for(course_key, learner, create=False):
    if create:
        thread, _ = CuratorThread.objects.get_or_create(course_key=course_key, learner=learner)
        return thread
    return CuratorThread.objects.filter(course_key=course_key, learner=learner).first()


def block_info(course_key, block_id):
    """
    ``(usage key, name)`` of a block of this course, or ``None`` for an empty, foreign or missing one.
    The name is kept with the message: a block may be renamed or deleted later.
    """
    from xmodule.modulestore.django import modulestore  # pylint: disable=import-outside-toplevel
    from xmodule.modulestore.exceptions import ItemNotFoundError  # pylint: disable=import-outside-toplevel

    # A key pasted into the address unencoded: «+» of the course key arrives as a space.
    block_id = (block_id or '').strip().replace(' ', '+')
    if not block_id:
        return None
    try:
        usage_key = UsageKey.from_string(block_id)
    except InvalidKeyError:
        return None
    if usage_key.course_key.for_branch(None) != course_key.for_branch(None):
        return None
    usage_key = usage_key.map_into_course(course_key)
    try:
        block = modulestore().get_item(usage_key, depth=0)
    except ItemNotFoundError:
        return None
    if block.category == 'course':
        return None
    return str(usage_key), (block.display_name_with_default or '')[:255]


def clean_text(text):
    text = (text or '').replace('\r\n', '\n').strip()
    if not text:
        raise ChatError('empty')
    if len(text) > MAX_TEXT:
        raise ChatError('too_long')
    return text


def _rate_limited(course_key, user):
    key = f'robbo-curator-chat:rate:{course_key}:{user.id}'
    cache.add(key, 0, RATE_WINDOW)
    try:
        count = cache.incr(key)
    except ValueError:  # expired between add and incr
        cache.set(key, 1, RATE_WINDOW)
        count = 1
    return count > RATE_LIMIT


def ask(course_key, learner, text, block_id=''):
    """A message of the learner in their own conversation. Returns the message."""
    text = clean_text(text)
    if _rate_limited(course_key, learner):
        raise ChatError('too_many')
    block = block_info(course_key, block_id)
    with transaction.atomic():
        thread = thread_for(course_key, learner, create=True)
        thread = CuratorThread.objects.select_for_update().get(id=thread.id)
        was_waiting = thread.waiting and not thread.closed
        message = CuratorMessage.objects.create(
            thread=thread, author=learner, from_curator=False, text=text,
            block_key=block[0] if block else '', block_label=block[1] if block else '',
        )
        now = timezone.now()
        thread.waiting, thread.closed, thread.updated, thread.learner_seen = True, False, now, now
        thread.save(update_fields=['waiting', 'closed', 'updated', 'learner_seen'])
        if not was_waiting:
            transaction.on_commit(lambda: _notify_curators(thread, message))
    return message


def answer(thread, curator, text):
    """A message of a curator. Returns the message."""
    text = clean_text(text)
    with transaction.atomic():
        thread = CuratorThread.objects.select_for_update().get(id=thread.id)
        # The learner already has an unread answer: one notification is enough.
        unread_before = thread.messages.filter(from_curator=True)
        if thread.learner_seen:
            unread_before = unread_before.filter(created__gt=thread.learner_seen)
        already_told = unread_before.exists()
        message = CuratorMessage.objects.create(thread=thread, author=curator, from_curator=True, text=text)
        thread.waiting, thread.updated = False, timezone.now()
        thread.save(update_fields=['waiting', 'updated'])
        if not already_told:
            transaction.on_commit(lambda: _notify_learner(thread, curator))
    return message


def set_closed(thread, closed):
    thread.closed = bool(closed)
    if closed:
        thread.waiting = False
    else:
        last = thread.messages.order_by('-created', '-id').first()
        thread.waiting = bool(last and not last.from_curator)
    thread.save(update_fields=['closed', 'waiting'])


def mark_seen(thread):
    thread.learner_seen = timezone.now()
    thread.save(update_fields=['learner_seen'])


def unread_answers(thread):
    if thread is None:
        return 0
    answers = thread.messages.filter(from_curator=True)
    if thread.learner_seen:
        answers = answers.filter(created__gt=thread.learner_seen)
    return answers.count()


def preview(text):
    text = ' '.join(text.split())
    return text if len(text) <= PREVIEW else text[:PREVIEW - 1].rstrip() + '…'


def _notify_curators(thread, message):
    from openedx.core.djangoapps.notifications.robbo_events import learner_name, lms_url, notify  # pylint: disable=import-outside-toplevel
    from .paths import thread_path  # pylint: disable=import-outside-toplevel
    try:
        recipients = access.curator_ids(thread.course_key) - {thread.learner_id}
        notify(recipients, thread.course_key, 'learner_progress', QUESTION_TYPE, {
            'learner_id': thread.learner_id,
            'learner_name': learner_name(thread.learner),
            'question': preview(message.text),
            'block_name': message.block_label,
        }, lms_url(thread_path(thread)))
    except Exception:  # pylint: disable=broad-except
        log.exception('Curator chat: question notification failed for thread %s', thread.id)


def _notify_learner(thread, curator):
    from openedx.core.djangoapps.notifications.robbo_events import lms_url, notify  # pylint: disable=import-outside-toplevel
    from .paths import learner_path  # pylint: disable=import-outside-toplevel
    try:
        notify([thread.learner_id], thread.course_key, 'learning', ANSWER_TYPE, {
            'curator_name': access.display_name(curator),
        }, lms_url(learner_path(thread.course_key)))
    except Exception:  # pylint: disable=broad-except
        log.exception('Curator chat: answer notification failed for thread %s', thread.id)


def retire_user(user):
    """Account retirement: the learner's conversations go, the curator's texts are blanked."""
    CuratorThread.objects.filter(learner=user).delete()
    CuratorMessage.objects.filter(author=user).update(text='', author=None)
