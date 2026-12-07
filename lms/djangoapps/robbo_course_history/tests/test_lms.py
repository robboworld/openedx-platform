# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (course history). See NOTICE at repository root.
"""
LMS side of the course history: staff actions are written by the middleware, the page and the
instructor dashboard tab are for platform staff and superusers only.
"""

from django.test import RequestFactory
from django.urls import reverse

from common.djangoapps.student.models import CourseEnrollment
from common.djangoapps.student.roles import CourseBetaTesterRole, CourseInstructorRole
from common.djangoapps.student.tests.factories import TEST_PASSWORD, UserFactory
from lms.djangoapps.robbo_course_history.models import CourseAction
from lms.djangoapps.robbo_course_history.views import dashboard_section
from openedx.core.djangolib.testing.utils import skip_unless_lms
from xmodule.modulestore.tests.django_utils import SharedModuleStoreTestCase
from xmodule.modulestore.tests.factories import CourseFactory


@skip_unless_lms
class CourseHistoryLmsTest(SharedModuleStoreTestCase):
    """Staff actions in the LMS, the history page and the dashboard tab."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.course = CourseFactory.create(display_name='История')
        cls.course_id = str(cls.course.id)

    def setUp(self):
        super().setUp()
        self.platform_staff = UserFactory.create(is_staff=True)
        self.instructor = UserFactory.create()
        CourseInstructorRole(self.course.id).add_users(self.instructor)
        self.learner = UserFactory.create(username='history-learner')

    def instructor_api(self, name, data, user=None):
        self.client.login(username=(user or self.platform_staff).username, password=TEST_PASSWORD)
        return self.client.post(
            reverse(name, kwargs={'course_id': self.course_id}), data,
            content_type='application/x-www-form-urlencoded',
        ) if isinstance(data, str) else self.client.post(reverse(name, kwargs={'course_id': self.course_id}), data)

    def test_enrollment_by_staff_is_written(self):
        response = self.instructor_api('students_update_enrollment', {
            'action': 'enroll', 'identifiers': self.learner.username, 'email_students': 'false',
        })
        assert response.status_code == 200
        assert CourseEnrollment.is_enrolled(self.learner, self.course.id)
        row = CourseAction.objects.get()
        assert (row.category, row.action, row.label) == ('learners', 'learners.enroll', 'Запись на курс')
        assert row.user == self.platform_staff
        assert row.target_user == self.learner
        assert row.source == 'lms'
        assert str(row.course_key) == self.course_id

    def test_urlencoded_form_is_read_too(self):
        response = self.instructor_api(
            'modify_access', f'unique_student_identifier={self.learner.username}&rolename=beta&action=allow',
            user=self.instructor,
        )
        assert response.status_code == 200
        assert CourseBetaTesterRole(self.course.id).has_user(self.learner)
        row = CourseAction.objects.get()
        assert (row.category, row.label, row.target_user) == ('team', 'Выдача роли «Бета-тестер»', self.learner)

    def test_failed_request_is_not_written(self):
        response = self.instructor_api('modify_access', {
            'unique_student_identifier': self.learner.username, 'rolename': 'no-such-role', 'action': 'allow',
        })
        assert response.status_code == 400
        assert not CourseAction.objects.exists()

    def test_learner_request_is_not_written(self):
        response = self.instructor_api('students_update_enrollment', {
            'action': 'enroll', 'identifiers': self.learner.username,
        }, user=self.learner)
        assert response.status_code == 403
        assert not CourseAction.objects.exists()

    def test_reading_a_table_is_not_written(self):
        assert self.instructor_api('get_students_features', {}).status_code == 200
        assert not CourseAction.objects.exists()

    def history(self, user, course_id=None, **params):
        self.client.login(username=user.username, password=TEST_PASSWORD)
        if course_id:
            url = reverse('robbo_course_history:course', kwargs={'course_id': course_id})
        else:
            url = reverse('robbo_course_history:all')
        return self.client.get(url, params)

    def test_page_only_for_platform_staff(self):
        self.instructor_api('students_update_enrollment', {'action': 'enroll', 'identifiers': self.learner.username})
        assert self.history(self.instructor, self.course_id).status_code == 404
        assert self.history(self.learner).status_code == 404
        response = self.history(self.platform_staff, self.course_id)
        assert response.status_code == 200
        self.assertContains(response, 'Запись на курс')
        self.assertContains(response, self.learner.username)
        # The admin look only: no link into the Django admin
        self.assertNotContains(response, f'href="{reverse("admin:index")}')
        superuser = UserFactory.create(is_superuser=True)
        assert self.history(superuser).status_code == 200

    def test_filters(self):
        self.instructor_api('students_update_enrollment', {'action': 'enroll', 'identifiers': self.learner.username})
        self.instructor_api('modify_access', {
            'unique_student_identifier': self.learner.username, 'rolename': 'beta', 'action': 'allow',
        })
        response = self.history(self.platform_staff, self.course_id, category='team')
        self.assertContains(response, 'Бета-тестер')
        self.assertNotContains(response, 'Запись на курс')
        response = self.history(self.platform_staff, self.course_id, person='someone-else')
        self.assertContains(response, 'Ничего не найдено')
        response = self.history(self.platform_staff, course=self.course.id.course)
        self.assertContains(response, self.course_id)

    def test_dashboard_tab(self):
        factory = RequestFactory()
        request = factory.get('/')
        request.user = self.instructor
        assert dashboard_section(request, self.course.id) is None
        request.user = self.platform_staff
        section = dashboard_section(request, self.course.id)
        assert section['section_key'] == 'robbo_course_history'
        assert 'Пока в истории ничего нет' in section['robbo_html']
