# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Run hourly under the LMS scheduler. Email and audit expiry are explicit options."""

from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import NotFound

from ...models import HiringClient, Invitation, RequestAudit
from ...registry import courses, working_course
from ...results import absolute_url
from ...sync import reconcile


def notify(run):
    """Send only a link. Staff permissions are checked again by Django admin."""
    coordinator = run.coordinator
    if not (
        coordinator and coordinator.is_active and coordinator.is_staff and coordinator.email
        and (coordinator.has_perm('robbo_hiring.view_invitation')
             or coordinator.has_perm('robbo_hiring.change_invitation'))
    ):
        return
    pending = Invitation.objects.filter(run=run, notified_at=None).exclude(review='')
    ids = list(pending.values_list('pk', flat=True))
    if not ids:
        return
    url = absolute_url(reverse('admin:robbo_hiring_invitation_changelist'))
    if send_mail(
        'Проверьте приглашения в LMS',
        f'Есть приглашения, которые требуют проверки. Откройте список в LMS.\n{url}',
        settings.DEFAULT_FROM_EMAIL, [coordinator.email],
    ):
        pending.filter(pk__in=ids).update(notified_at=timezone.now())


class Command(BaseCommand):
    help = 'Сверить приглашения HR и обновить журнал зачислений и результатов.'

    def add_arguments(self, parser):
        parser.add_argument('--notify', action='store_true', help='Уведомить назначенных координаторов.')
        parser.add_argument('--prune-audit', action='store_true', help='Удалить записи аудита старше 90 дней.')

    def handle(self, *args, **options):
        processed = 0
        for client in HiringClient.objects.filter(enabled=True):
            for _, course in courses(client):
                try:
                    with transaction.atomic():
                        run, overview = working_course(client, course.id, lock=True)
                        reconcile(run, overview)
                except NotFound:
                    continue
                processed += 1
                if options['notify']:
                    notify(run)
        if options['prune_audit']:
            RequestAudit.objects.filter(timestamp__lt=timezone.now() - timedelta(days=90)).delete()
        self.stdout.write(f'Обработано запусков HR — {processed}.')
