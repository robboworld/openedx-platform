# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (curator chat). See NOTICE at repository root.
"""
The curator chat: who the curators of a course are, and the conversations of learners with them.
Docs: docs/curator-chat.md in the meta repo.
"""

from django.contrib.auth import get_user_model
from django.db import models
from django.utils import timezone
from opaque_keys.edx.django.models import CourseKeyField

User = get_user_model()

MAX_TEXT = 4000


class CuratorChatSwitch(models.Model):
    """
    «Вопрос куратору» on or off in a course. No row: ``settings.ROBBO_CURATOR_CHAT_DEFAULT_ENABLED``
    (off unless set: the course admin turns it on). Off: no course tab and no button under units, learners cannot write; the old
    conversations stay, learners read them, curators read and answer them.

    .. no_pii:
    """

    course_key = CourseKeyField(max_length=255, unique=True)
    enabled = models.BooleanField(default=True)
    changed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    changed = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = 'curator chat switch'

    def __str__(self):
        return f'{self.course_key}: {"on" if self.enabled else "off"}'


class CourseCurator(models.Model):
    """
    An explicit curator of a course. No rows for a course: the curators are its whole team (staff,
    instructor, limited staff). Platform staff and superusers can also select themselves outside
    the team. In that case added_by identifies the self-assignment.

    .. no_pii:
    """

    course_key = CourseKeyField(max_length=255, db_index=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    added_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = 'course curator'
        unique_together = [('course_key', 'user')]

    def __str__(self):
        return f'{self.course_key}: {self.user_id}'


class CuratorThread(models.Model):
    """
    The conversation of one learner with the curators of one course.

    ``waiting``: the last message is the learner's, no curator has answered it yet (the curators'
    queue). ``closed``: a curator marked the question as solved; a new message of the learner opens
    the conversation again. ``learner_seen``: when the learner last opened the conversation, for the
    «новый ответ» mark and for not sending a notification per message.

    .. pii: The learner (a foreign key); the messages are in CuratorMessage.
    .. pii_types: id
    .. pii_retirement: local_api
    """

    course_key = CourseKeyField(max_length=255)
    learner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    created = models.DateTimeField(default=timezone.now)
    updated = models.DateTimeField(default=timezone.now)
    waiting = models.BooleanField(default=False)
    closed = models.BooleanField(default=False)
    learner_seen = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'curator conversation'
        unique_together = [('course_key', 'learner')]
        indexes = [models.Index(fields=['course_key', 'waiting', 'updated'], name='robbo_cc_queue')]
        ordering = ('-updated', '-id')

    def __str__(self):
        return f'{self.course_key}: {self.learner_id}'


class CuratorMessage(models.Model):
    """
    One message of a conversation. ``from_curator`` is stored and not derived from the author: a
    member of the team can also be a learner of the course. A message may point to a block of the
    course (``block_key``); its name at the time is kept in ``block_label``.

    .. pii: Free text written by a learner (often a child) or a curator.
    .. pii_types: other
    .. pii_retirement: local_api
    """

    thread = models.ForeignKey(CuratorThread, on_delete=models.CASCADE, related_name='messages')
    author = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    from_curator = models.BooleanField(default=False)
    text = models.TextField(max_length=MAX_TEXT)
    block_key = models.CharField(max_length=255, blank=True)
    block_label = models.CharField(max_length=255, blank=True)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = 'curator message'
        ordering = ('created', 'id')

    def __str__(self):
        return f'{self.thread_id}: {self.created:%Y-%m-%d %H:%M}'
