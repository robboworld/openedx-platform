"""
Robbo: one-off. Since v1.3.107 the certificate offer letter (learning.learner_certificate_offer) is off
by default, but settings saved earlier still have email on — the old default. This turns it off:

* in the stored settings «Для всех курсов» (UserPreference robbo_notification_account_config);
* in every course setting (CourseNotificationPreference, active or not).

Users who ticked «news and mailings» at registration (UserAttribute is_marketable = 'true') are left
alone: their preset turns the letter on. The site (bell) channel and the cadence are not changed.
A user who turned the letter on by hand looks the same as the old default and is turned off too.

    ./manage.py lms robbo_certificate_offer_email_off --dry-run   # counts only, writes nothing
    ./manage.py lms robbo_certificate_offer_email_off

Prints counts only, never users. Running it again changes nothing.

Copyright (C) 2026 Robbo <https://robbo.ru>
SPDX-License-Identifier: AGPL-3.0-only
Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""
import json

from django.core.management.base import BaseCommand
from django.db import transaction

from common.djangoapps.student.models import UserAttribute
from openedx.core.djangoapps.notifications.models import CourseNotificationPreference
from openedx.core.djangoapps.notifications.robbo_account import ACCOUNT_KEY
from openedx.core.djangoapps.user_api.models import UserPreference

APP, TYPE_ID = 'learning', 'learner_certificate_offer'
KEY = f'{APP}.{TYPE_ID}'
IS_MARKETABLE = 'is_marketable'
CHUNK = 500


def marketable_user_ids():
    return set(UserAttribute.objects.filter(name=IS_MARKETABLE, value='true').values_list('user_id', flat=True))


def account_email_off(values):
    """Turns the letter off in stored settings «Для всех курсов». True when it was on."""
    channels = (values or {}).get(KEY) if isinstance(values, dict) else None
    if not isinstance(channels, dict) or channels.get('email') is not True:
        return False
    channels['email'] = False
    return True


def account_value_with_email_off(raw):
    """Return updated account JSON, or None when there is nothing to write."""
    try:
        values = json.loads(raw) if raw else None
    except ValueError:
        return None
    if account_email_off(values):
        return json.dumps(values)
    return None


def course_email_off(config):
    """Turns the letter off in a course config (unless email is locked there). True when it was on."""
    if not isinstance(config, dict):
        return False
    app_config = config.get(APP)
    if not isinstance(app_config, dict):
        return False
    notification_types = app_config.get('notification_types')
    if not isinstance(notification_types, dict):
        return False
    type_config = notification_types.get(TYPE_ID)
    if not isinstance(type_config, dict) or type_config.get('email') is not True:
        return False
    non_editable = app_config.get('non_editable')
    if non_editable is not None:
        if not isinstance(non_editable, dict):
            return False
        locked_channels = non_editable.get(TYPE_ID, [])
        if not isinstance(locked_channels, list) or 'email' in locked_channels:
            return False
    type_config['email'] = False
    return True


def course_value_with_email_off(config):
    """Return updated course JSON, or None when there is nothing to write."""
    return config if course_email_off(config) else None


def update_locked_value(row, field, with_email_off):
    """Read the current value under a row lock before applying the change."""
    current = row.select_for_update().values_list(field, flat=True).first()
    updated = with_email_off(current)
    if updated is None:
        return False
    # Keep post_save signals and automatic timestamp changes out of this update.
    return bool(row.update(**{field: updated}))


def run(dry_run=False):
    """Returns counts: what changes (or would change) and what is kept for subscribers."""
    marketable = marketable_user_ids()
    totals = {
        'account_settings_changed': 0,
        'account_settings_kept_subscribed': 0,
        'course_settings_changed': 0,
        'course_settings_kept_subscribed': 0,
    }
    users = set()

    accounts = UserPreference.objects.filter(key=ACCOUNT_KEY)
    rows = accounts.order_by('pk').values_list('id', 'user_id', 'value')
    for pk, user_id, raw in rows.iterator(chunk_size=CHUNK):
        if account_value_with_email_off(raw) is None:
            continue
        if user_id in marketable:
            totals['account_settings_kept_subscribed'] += 1
            continue
        if dry_run or update_locked_value(accounts.filter(pk=pk), 'value', account_value_with_email_off):
            totals['account_settings_changed'] += 1
            users.add(user_id)

    courses = CourseNotificationPreference.objects.all()
    field = 'notification_preference_config'
    rows = courses.order_by('pk').values_list('id', 'user_id', field)
    for pk, user_id, config in rows.iterator(chunk_size=CHUNK):
        if not course_email_off(config):
            continue
        if user_id in marketable:
            totals['course_settings_kept_subscribed'] += 1
            continue
        if dry_run or update_locked_value(courses.filter(pk=pk), field, course_value_with_email_off):
            totals['course_settings_changed'] += 1
            users.add(user_id)

    totals['users_changed'] = len(users)
    totals['subscribed_users'] = len(marketable)
    return totals


class Command(BaseCommand):
    """Update stored notification settings for the new certificate email default."""

    help = ('Robbo: turn the certificate offer letter off in saved notification settings (old default), '
            'except for users subscribed to news and mailings.')

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Only count, write nothing.')

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        if dry_run:
            totals = run(dry_run=True)
        else:
            with transaction.atomic():
                totals = run()
        self.stdout.write('DRY RUN — nothing written' if dry_run else 'Written')
        for name, count in totals.items():
            self.stdout.write(f'{name}: {count}')
