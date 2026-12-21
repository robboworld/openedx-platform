# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Disable course forums without changing posting rules, topics or provider settings."""

from uuid import UUID, uuid4

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from opaque_keys import InvalidKeyError
from opaque_keys.edx.keys import CourseKey

from openedx.core.djangoapps.content.course_overviews.models import CourseOverview
from openedx.core.djangoapps.discussions.models import DiscussionsConfiguration


class Command(BaseCommand):
    """Use the existing model history as a transactional record of each batch."""

    help = 'Отключить обсуждения в существующих курсах. По умолчанию только показать план.'

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument('--keep-course', help='Оставить обсуждения в одном курсе с указанным ключом.')
        mode.add_argument('--restore', type=UUID, help='Вернуть настройки по идентификатору операции.')
        parser.add_argument('--apply', action='store_true', help='Применить изменения.')

    @transaction.atomic
    def handle(self, *args, **options):
        restore = options['restore']
        apply = options['apply']
        courses = CourseOverview.objects.values('id')
        configs = DiscussionsConfiguration.objects.filter(context_key__in=courses).order_by('context_key')
        if apply:
            configs = configs.select_for_update()

        if restore:
            targets = self.restore_targets(configs, restore)
        else:
            targets = configs.filter(enabled=True)
            if options['keep_course'] is not None:
                try:
                    key = CourseKey.from_string(options['keep_course'])
                except InvalidKeyError as exc:
                    raise CommandError('Некорректный ключ курса.') from exc
                if not targets.filter(context_key=key).exists():
                    raise CommandError('Курс не найден или обсуждения в нём уже отключены.')
                targets = targets.exclude(context_key=key)
            targets = list(targets)

        action = 'Включить' if restore else 'Отключить'
        self.stdout.write(f'{action} обсуждения в курсах — {len(targets)}.')
        if not apply or not targets:
            return

        batch = restore or uuid4()
        reason = f'robbo-restore:{batch}' if restore else f'robbo-disable:{batch}'
        for config in targets:
            config.enabled = bool(restore)
            # django-simple-history reads this attribute when saving the revision.
            config._change_reason = reason  # pylint: disable=protected-access
            config.save(update_fields=['enabled', 'modified'])

        if DiscussionsConfiguration.history.filter(history_change_reason=reason).count() != len(targets):
            raise CommandError('Не удалось сохранить историю операции. Изменения отменены.')
        self.stdout.write(f'Идентификатор операции — {batch}')

    @staticmethod
    def restore_targets(configs, batch):
        """Re-enable only the courses disabled by this batch, unless edited since."""
        entries = DiscussionsConfiguration.history.filter(history_change_reason=f'robbo-disable:{batch}')
        saved = dict(entries.values_list('context_key', 'history_id'))
        if not saved:
            raise CommandError('Операция не найдена.')
        targets = list(configs.filter(context_key__in=saved))
        if len(targets) != len(saved) or any(
            config.enabled or config.history.latest().history_id != saved[config.context_key]
            for config in targets
        ):
            raise CommandError('После операции курсы или настройки изменились. Восстановление отменено.')
        return targets
