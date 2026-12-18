# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""
Extra components ticked in the «New course» form (cms/djangoapps/contentstore/robbo_new_course_modules.py).
"""

from unittest import mock

from django.test import override_settings
from django.urls import reverse
from opaque_keys.edx.keys import CourseKey

from cms.djangoapps.contentstore.tests.utils import CourseTestCase
from xmodule.modulestore.django import modulestore

# 'done' and 'edx_sga' come with the platform requirements; the third one is not installed anywhere.
OFFER = ('edx_sga', 'robbo_not_installed_block', 'done')


@override_settings(ROBBO_NEW_COURSE_MODULES=OFFER)
class NewCourseModulesTest(CourseTestCase):
    """Studio home offers the installed blocks of the setting, course creation stores the ticked ones."""

    def home(self):
        response = self.client.get(reverse('cms.djangoapps.contentstore:v1:home'))
        self.assertEqual(response.status_code, 200)
        return response.data['robbo_new_course_modules']

    def create(self, run, advanced_modules):
        """Create a course with the requested advanced modules."""
        response = self.client.ajax_post('/course/', {
            'org': 'RobboX',
            'number': 'Mods',
            'run': run,
            'display_name': 'Модули',
            'advanced_modules': advanced_modules,
        })
        self.assertEqual(response.status_code, 200)
        course_key = CourseKey.from_string(response.json()['course_key'])
        return modulestore().get_course(course_key).advanced_modules

    def test_offer_has_installed_blocks_in_setting_order(self):
        offer = self.home()
        self.assertEqual([item['type'] for item in offer], ['edx_sga', 'done'])
        self.assertTrue(all(item['display_name'] for item in offer))

    def test_ticked_blocks_go_to_advanced_module_list(self):
        self.assertEqual(self.create('T1', ['done', 'edx_sga']), ['edx_sga', 'done'])

    def test_unknown_blocks_and_junk_are_dropped(self):
        self.assertEqual(
            self.create('T2', ['done', 'robbo_not_installed_block', 'poll', 7, 'done']),
            ['done'],
        )
        self.assertEqual(self.create('T3', 'done'), [])

    def test_nothing_ticked_keeps_empty_list(self):
        self.assertEqual(self.create('T4', []), [])

    @mock.patch.dict('django.conf.settings.FEATURES', {'DISABLE_ADVANCED_SETTINGS': True})
    def test_no_advanced_settings_access_no_offer_and_list_ignored(self):
        self.user.is_staff = False
        self.user.is_superuser = False
        self.user.save()
        with mock.patch('cms.djangoapps.contentstore.views.course.is_content_creator', return_value=True):
            self.assertEqual(self.create('T5', ['done']), [])
        self.assertEqual(self.home(), [])
