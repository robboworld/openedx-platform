# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (course history). See NOTICE at repository root.
"""
Studio side of the course history (lms/djangoapps/robbo_course_history): edits of blocks, settings and
the team are written. Here and not in the app: these tests need the Studio settings and URLs.
"""

from django.urls import reverse

from cms.djangoapps.contentstore.tests.utils import CourseTestCase
from cms.djangoapps.contentstore.utils import reverse_course_url, reverse_usage_url
from common.djangoapps.student.tests.factories import UserFactory
from lms.djangoapps.robbo_course_history.models import CourseAction
from openedx.core.djangolib.testing.utils import skip_unless_cms


@skip_unless_cms
class StudioHistoryTest(CourseTestCase):
    """Requests of the course outline, the unit page, the settings pages and the team page."""

    def rows(self):
        return list(CourseAction.objects.filter(course_key=self.course.id).order_by('id'))

    def create_chapter(self, name='Раздел'):
        """Create a chapter for the history tests."""
        response = self.client.ajax_post(reverse('xblock_handler'), {
            'parent_locator': str(self.course.location), 'category': 'chapter', 'display_name': name,
        })
        assert response.status_code == 200
        return response.json()['locator']

    def test_block_lifecycle(self):
        chapter = self.create_chapter()
        url = reverse_usage_url('xblock_handler', chapter)
        self.client.ajax_post(url, {'metadata': {'display_name': 'Введение'}})
        self.client.ajax_post(url, {'metadata': {'display_name': 'Введение'}})  # saved again, nothing changed
        self.client.ajax_post(url, {'metadata': {'visible_to_staff_only': True}})
        assert self.client.delete(url, HTTP_ACCEPT='application/json').status_code == 204

        create, rename, settings, delete = self.rows()
        assert (create.action, create.label, create.object_label) == ('block.create', 'Создание', 'раздел «Раздел»')
        assert create.user == self.user and create.source == 'cms' and create.object_key == chapter
        assert rename.action == 'block.rename'
        assert rename.details['changes'] == [{'name': 'display_name', 'label': 'Название', 'old': 'Раздел',
                                              'new': 'Введение'}]
        assert settings.details['changes'] == [{'name': 'visible_to_staff_only', 'label': 'Скрыто от учащихся',
                                                'old': 'нет', 'new': 'да'}]
        assert (delete.action, delete.object_label) == ('block.delete', 'раздел «Введение»')

    def test_repeated_edits_merge(self):
        chapter = self.create_chapter()
        url = reverse_usage_url('xblock_handler', chapter)
        self.client.ajax_post(url, {'metadata': {'visible_to_staff_only': True}})
        self.client.ajax_post(url, {'metadata': {'visible_to_staff_only': False}})
        settings = self.rows()[-1]
        assert settings.count == 2
        assert settings.details['changes'][0]['old'] == 'нет' and settings.details['changes'][0]['new'] == 'нет'

    def test_schedule_and_details(self):
        url = reverse_course_url('settings_handler', self.course.id)
        details = self.client.get_json(url).json()
        details['short_description'] = 'Проверка'
        assert self.client.ajax_post(url, details).status_code == 200
        row = self.rows()[-1]
        assert (row.category, row.label) == ('settings', 'Расписание и подробности')
        assert {'name': 'short_description', 'label': 'Краткое описание', 'old': '—', 'new': 'Проверка'} \
            in row.details['changes']

    def test_course_team(self):
        member = UserFactory.create(email='history-member@example.com')
        url = reverse_course_url('course_team_handler', self.course.id, kwargs={'email': member.email})
        assert self.client.ajax_post(url, {'role': 'staff'}).status_code == 204
        assert self.client.delete(url, HTTP_ACCEPT='application/json').status_code == 204
        add, remove = self.rows()
        assert (add.category, add.label, add.target_user) == ('team', 'Добавление в команду курса', member)
        assert add.details['changes'][0]['new'] == 'Сотрудник'
        assert (remove.label, remove.target_user) == ('Исключение из команды курса', member)

    def test_failed_request_is_not_written(self):
        response = self.client.ajax_post(reverse('xblock_handler'), {'parent_locator': 'junk'})
        assert response.status_code >= 400
        assert not self.rows()
