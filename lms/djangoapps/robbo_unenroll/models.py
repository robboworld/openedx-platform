# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (unenroll survey). See NOTICE at repository root.

"""Answers to the unenroll survey."""

from django.db import models
from django.utils import timezone
from opaque_keys.edx.django.models import CourseKeyField


class UnenrollAnswer(models.Model):
    """
    Why one learner left a course, without the learner: no user, no free text, the day but not the
    time (the time would match the enrollment history). Most learners are children.

    .. no_pii:
    """

    # The options of the survey in the learner dashboard MFE (UnenrollConfirmModal/constants.js).
    REASONS = [
        ('prereqs', 'Не хватает знаний'),
        ('difficulty', 'Слишком трудный материал'),
        ('goals', 'Не поможет достичь целей'),
        ('broken', 'Что-то сломалось'),
        ('time', 'Нет времени'),
        ('browse', 'Хотелось только посмотреть'),
        ('support', 'Нет достаточной поддержки'),
        ('quality', 'Не устраивает качество материалов'),
        ('easy', 'Слишком простой материал'),
        ('custom', 'Другое'),
    ]

    course_id = CourseKeyField(max_length=255, db_index=True)
    reason = models.CharField(max_length=32, choices=REASONS, db_index=True)
    day = models.DateField(default=timezone.localdate, db_index=True)

    class Meta:
        verbose_name = 'unenroll survey answer'
        ordering = ('-day', '-id')

    def __str__(self):
        return f'{self.course_id}: {self.reason}'
