# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Per-application allowlist, invitation register and ordered change journal."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from opaque_keys.edx.django.models import CourseKeyField

ORG = 'RobboHR'
ORG_FILTER = f'content_org:{ORG}'
READ = 'robbo_hiring:read'
INVITE = 'robbo_hiring:invite'


class HiringClient(models.Model):
    """
    The switch is authoritative even for an already issued JWT.

    .. no_pii:
    """

    application = models.OneToOneField('oauth2_provider.Application', on_delete=models.CASCADE)
    enabled = models.BooleanField('Доступ разрешён', default=False)

    class Meta:
        verbose_name = 'клиент HR API'
        verbose_name_plural = 'Клиенты HR API'

    def __str__(self):
        return f'HR #{self.pk} · {self.application.name}'


class HiringCourse(models.Model):
    """
    Only explicitly configured working runs can be exported.

    .. pii: A link to the staff member responsible for reviewing discrepancies.
    .. pii_types: id
    .. pii_retirement: retained
    """

    class Kind(models.TextChoices):
        WORKING = 'working', 'Рабочий'
        TEST = 'test', 'Тестовый'
        SERVICE = 'service', 'Служебный'

    client = models.ForeignKey(HiringClient, on_delete=models.CASCADE)
    course_id = CourseKeyField(max_length=255)
    kind = models.CharField('Тип запуска', max_length=10, choices=Kind.choices)
    share_certificate_links = models.BooleanField('Публикация ссылок проверена и разрешена', default=False)
    coordinator = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', limit_choices_to={'is_staff': True, 'is_active': True},
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('client', 'course_id'), name='hiring_client_course'),
        ]
        verbose_name = 'запуск HR'
        verbose_name_plural = 'Запуски HR'

    def clean(self):
        if getattr(self.course_id, 'org', None) != ORG:
            raise ValidationError({'course_id': f'Разрешена только организация {ORG}.'})

    def __str__(self):
        return f'HR #{self.client_id} · {self.course_id}'


class Invitation(models.Model):
    """
    An opaque HR identifier is bound to at most one learner per run.

    .. pii: Applicant email, HR identifier, learner reference, city group and enrollment history.
    .. pii_types: email_address, id, location, other
    .. pii_retirement: retained
    """

    class Reason(models.TextChoices):
        WAIT = 'waiting', 'Запись или подтверждение почты не найдены за 24 часа'
        EMAIL = 'email', 'Почта изменилась или неоднозначна'
        GROUP = 'group', 'Группа не совпадает с приглашением'
        EARLY = 'early', 'Запись на курс предшествует регистрации приглашения'
        STAFF = 'staff', 'Пользователь входит в команду курса или персонал'

    run = models.ForeignKey(HiringCourse, on_delete=models.CASCADE)
    candidate_id = models.CharField(max_length=100)
    email = models.EmailField()
    group_id = models.PositiveBigIntegerField()
    group = models.CharField(max_length=255, db_column='cohort_name')
    invited_at = models.DateTimeField()
    registered_at = models.DateTimeField(default=timezone.now)
    learner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, related_name='+')
    is_active = models.BooleanField(null=True)
    enrolled_at = models.DateTimeField(null=True)
    history_at = models.DateTimeField(null=True)
    fingerprint = models.CharField(max_length=64, blank=True)
    review = models.CharField('Причина проверки', max_length=16, choices=Reason.choices, blank=True)
    notified_at = models.DateTimeField(null=True)
    allow_existing = models.BooleanField('Предыдущая запись проверена координатором', default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('run', 'candidate_id'), name='hiring_run_candidate'),
            models.UniqueConstraint(fields=('run', 'email'), name='hiring_run_email'),
            models.UniqueConstraint(fields=('run', 'learner'), name='hiring_run_learner'),
        ]
        verbose_name = 'приглашение'
        verbose_name_plural = 'Сверка приглашений'

    def __str__(self):
        return f'Приглашение №{self.pk}'


class Change(models.Model):
    """
    Append-only. The primary key is the cursor, independent of event timestamps.

    .. pii: Enrollment changes linked to an invitation.
    .. pii_types: id, other
    .. pii_retirement: retained
    """

    class Kind(models.TextChoices):
        ENROLLED = 'enrolled', 'Записан'
        WITHDRAWN = 'withdrawn', 'Отчислен'
        UPDATED = 'updated', 'Обновлён результат'

    invitation = models.ForeignKey(Invitation, on_delete=models.CASCADE)
    status = models.CharField(max_length=10, choices=Kind.choices)
    occurred_at = models.DateTimeField()


class RequestAudit(models.Model):
    """
    No bearer credentials, request bodies, candidate IDs or raw query strings.

    .. no_pii:
    """

    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    request_id = models.UUIDField(unique=True)
    application_id = models.PositiveBigIntegerField(null=True)
    operation = models.CharField(max_length=32)
    course = models.CharField(max_length=255, blank=True)
    status = models.PositiveSmallIntegerField()
    count = models.PositiveIntegerField(default=0)
