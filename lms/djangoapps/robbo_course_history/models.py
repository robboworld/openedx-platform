# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (course history). See NOTICE at repository root.
"""The course history: one row per action of a person on a course."""

from django.contrib.auth import get_user_model
from django.db import models
from django.utils import timezone
from opaque_keys.edx.django.models import CourseKeyField

User = get_user_model()


class CourseAction(models.Model):
    """
    One action of a person on a course: an edit in Studio, a change of the settings or of the team,
    a staff action in the LMS (enrollments, groups, grades, certificates, reports).

    Repeats of an edit of the same object by the same person within ``recorder.MERGE_WINDOW`` add to
    ``count`` of one row: saving a block five times in a row is one line. Rows are kept for good,
    also after the course is deleted.

    .. pii: Who acted and whom it concerned (users, and the logins or emails staff typed in the LMS,
        kept in ``details``), names of blocks, old and new values of settings.
    .. pii_types: id, username, email_address, other
    .. pii_retirement: retained
    """

    CONTENT = 'content'
    SETTINGS = 'settings'
    TEAM = 'team'
    LEARNERS = 'learners'
    CATEGORIES = [
        (CONTENT, 'Содержимое'),
        (SETTINGS, 'Настройки'),
        (TEAM, 'Команда курса'),
        (LEARNERS, 'Учащиеся'),
    ]
    SOURCES = [('cms', 'Студия'), ('lms', 'LMS')]

    # Indexed together with ``updated`` (Meta.indexes): the page lists one course, newest first.
    course_key = CourseKeyField(max_length=255)
    # First and last occurrence; they differ only for merged repeats (count > 1).
    created = models.DateTimeField(default=timezone.now)
    updated = models.DateTimeField(default=timezone.now, db_index=True)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    source = models.CharField(max_length=8, choices=SOURCES)
    category = models.CharField(max_length=16, choices=CATEGORIES)
    # Stable code of the action (block.publish, team.role_add…): what the rows are grouped and merged by.
    action = models.CharField(max_length=64)
    # What was done, as the page shows it: «Опубликовал», «Изменил расписание и описание».
    label = models.CharField(max_length=255)
    # The block, group, file… the action was on: its key and its name at the time.
    object_key = models.CharField(max_length=255, blank=True)
    object_label = models.CharField(max_length=255, blank=True)
    # The person the action concerned: a new member of the team, an enrolled or graded learner.
    target_user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    # Changed fields with old and new values, identifiers typed by staff, file names: see actions.py.
    details = models.JSONField(default=dict, blank=True)
    count = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = 'course action'
        ordering = ('-updated', '-id')
        indexes = [models.Index(fields=['course_key', 'updated'], name='robbo_ch_course_updated')]

    def __str__(self):
        return f'{self.course_key}: {self.label}'
