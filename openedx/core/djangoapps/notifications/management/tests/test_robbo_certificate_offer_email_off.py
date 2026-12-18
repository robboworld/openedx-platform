# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Robbo: the certificate offer letter turned off in saved settings (robbo_certificate_offer_email_off)."""

import json
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.db.models import QuerySet
from django.test import TestCase
from opaque_keys.edx.keys import CourseKey

from common.djangoapps.student.models import UserAttribute
from common.djangoapps.student.tests.factories import UserFactory
from openedx.core.djangoapps.notifications import robbo_account
from openedx.core.djangoapps.notifications.base_notification import NotificationAppManager
from openedx.core.djangoapps.notifications.models import CourseNotificationPreference
from openedx.core.djangoapps.user_api.models import UserPreference

COMMAND = 'robbo_certificate_offer_email_off'
APP, TYPE_ID = 'learning', 'learner_certificate_offer'
KEY = f'{APP}.{TYPE_ID}'
COURSE = CourseKey.from_string('course-v1:Robbo+Offer+2026')
OTHER_COURSE = CourseKey.from_string('course-v1:Robbo+Offer2+2026')


def _course_config(email):
    """A course config saved before v1.3.107: the letter as the old default (on) or off."""
    config = NotificationAppManager().get_notification_app_preferences()
    config[APP]['notification_types'][TYPE_ID]['email'] = email
    return config


class CertificateOfferEmailOffTests(TestCase):
    """Old default (email on) goes off; subscribers, the bell and other types are left alone."""

    def _user(self, account_email=None, course_emails=(), marketable=None):
        """Create a user with the requested account and course preferences."""
        user = UserFactory.create()
        for course, email in zip((COURSE, OTHER_COURSE), course_emails):
            CourseNotificationPreference.objects.create(
                user=user, course_id=course, notification_preference_config=_course_config(email),
            )
        if account_email is not None:
            values = {KEY: {'web': True, 'email': account_email, 'email_cadence': 'Immediately'},
                      'learning.curator_answer': {'web': True, 'email': True, 'email_cadence': 'Immediately'}}
            UserPreference.objects.create(user=user, key=robbo_account.ACCOUNT_KEY, value=json.dumps(values))
        if marketable is not None:
            UserAttribute.set_user_attribute(user, 'is_marketable', marketable)
        return user

    def _account(self, user):
        return json.loads(UserPreference.get_value(user, robbo_account.ACCOUNT_KEY))

    def _courses(self, user):
        return [
            p.notification_preference_config[APP]['notification_types'][TYPE_ID]
            for p in CourseNotificationPreference.objects.filter(user=user).order_by('course_id')
        ]

    def _run(self, *args):
        out = StringIO()
        call_command(COMMAND, *args, stdout=out)
        return dict(
            (name, int(count)) for name, count in
            (line.split(': ') for line in out.getvalue().splitlines() if ': ' in line)
        ), out.getvalue()

    def _run_with_edits_after_scan(self, account, values, course, config):
        """Simulate preference changes between the initial scan and the update."""
        iterator = QuerySet.iterator

        def edit_after_scan(queryset, *args, **kwargs):
            for row in iterator(queryset, *args, **kwargs):
                if queryset.model is UserPreference and row[0] == account.pk:
                    UserPreference.objects.filter(pk=account.pk).update(value=json.dumps(values))
                if queryset.model is CourseNotificationPreference and row[0] == course.pk:
                    CourseNotificationPreference.objects.filter(pk=course.pk).update(
                        notification_preference_config=config,
                    )
                yield row

        with patch.object(QuerySet, 'iterator', edit_after_scan):
            return self._run()

    def setUp(self):
        super().setUp()
        self.old = self._user(account_email=True, course_emails=(True, True), marketable='false')
        self.no_attribute = self._user(course_emails=(True,))  # e.g. migrated from Koa, no stored settings
        self.subscribed = self._user(account_email=True, course_emails=(True,), marketable='true')
        self.already_off = self._user(account_email=False, course_emails=(False,))

    def test_dry_run_counts_and_writes_nothing(self):
        totals, output = self._run('--dry-run')
        assert 'DRY RUN' in output
        assert totals['account_settings_changed'] == 1
        assert totals['account_settings_kept_subscribed'] == 1
        assert totals['course_settings_changed'] == 3
        assert totals['course_settings_kept_subscribed'] == 1
        assert totals['users_changed'] == 2
        assert totals['subscribed_users'] == 1
        assert self._account(self.old)[KEY]['email'] is True
        assert all(c['email'] is True for c in self._courses(self.old))
        # no personal data in the output
        for user in (self.old, self.no_attribute, self.subscribed):
            assert user.username not in output and user.email not in output

    def test_old_default_goes_off(self):
        totals, _ = self._run()
        assert totals['users_changed'] == 2
        account = self._account(self.old)
        assert account[KEY] == {'web': True, 'email': False, 'email_cadence': 'Immediately'}
        assert account['learning.curator_answer']['email'] is True  # other types untouched
        assert all(c['email'] is False and c['web'] is True for c in self._courses(self.old))
        assert self._courses(self.no_attribute)[0]['email'] is False

    def test_subscribers_keep_the_letter(self):
        self._run()
        assert self._account(self.subscribed)[KEY]['email'] is True
        assert self._courses(self.subscribed)[0]['email'] is True

    def test_second_run_changes_nothing(self):
        self._run()
        totals, _ = self._run()
        assert totals['account_settings_changed'] == 0
        assert totals['course_settings_changed'] == 0
        assert totals['users_changed'] == 0

    def test_locked_email_is_left_alone(self):
        config = _course_config(True)
        config[APP].setdefault('non_editable', {})[TYPE_ID] = ['email']
        CourseNotificationPreference.objects.filter(user=self.no_attribute).update(
            notification_preference_config=config,
        )
        totals, _ = self._run()
        assert totals['course_settings_changed'] == 2
        assert self._courses(self.no_attribute)[0]['email'] is True

    def test_unexpected_course_json_is_skipped(self):
        configs = [
            ['legacy'],
            {APP: 'legacy'},
            {APP: {'notification_types': ['legacy']}},
            {APP: {'notification_types': {TYPE_ID: ['legacy']}}},
            {APP: {'notification_types': {TYPE_ID: {'email': True}}, 'non_editable': 'legacy'}},
            {APP: {'notification_types': {TYPE_ID: {'email': True}}, 'non_editable': {TYPE_ID: 1}}},
        ]
        records = [
            CourseNotificationPreference.objects.create(
                user=UserFactory(), course_id=COURSE, notification_preference_config=config,
            )
            for config in configs
        ]

        dry_run, _ = self._run('--dry-run')
        written, _ = self._run()
        assert dry_run == written
        assert written['course_settings_changed'] == 3
        for record, config in zip(records, configs):
            record.refresh_from_db()
            assert record.notification_preference_config == config
        assert self._courses(self.no_attribute)[0]['email'] is False

    def test_preserves_edits_made_after_scanning_account_and_course(self):
        account = UserPreference.objects.get(user=self.old, key=robbo_account.ACCOUNT_KEY)
        values = json.loads(account.value)
        values[KEY].update(web=False, email_cadence='Daily')
        values['learning.curator_answer']['email'] = False

        course = CourseNotificationPreference.objects.get(user=self.old, course_id=COURSE)
        config = course.notification_preference_config
        config[APP]['notification_types'][TYPE_ID].update(web=False, email_cadence='Daily')
        config[APP]['notification_types']['curator_answer']['email'] = True
        totals, _ = self._run_with_edits_after_scan(account, values, course, config)

        assert totals['account_settings_changed'] == 1
        assert totals['course_settings_changed'] == 3
        values[KEY]['email'] = False
        config[APP]['notification_types'][TYPE_ID]['email'] = False
        assert self._account(self.old) == values
        course.refresh_from_db()
        assert course.notification_preference_config == config

    def test_rereads_email_and_lock_before_writing(self):
        account = UserPreference.objects.get(user=self.old, key=robbo_account.ACCOUNT_KEY)
        values = json.loads(account.value)
        values[KEY]['email'] = False
        course = CourseNotificationPreference.objects.get(user=self.old, course_id=COURSE)
        config = course.notification_preference_config
        config[APP]['non_editable'][TYPE_ID] = ['email']
        totals, _ = self._run_with_edits_after_scan(account, values, course, config)

        assert totals['account_settings_changed'] == 0
        assert totals['course_settings_changed'] == 2
        assert self._account(self.old) == values
        course.refresh_from_db()
        assert course.notification_preference_config == config
