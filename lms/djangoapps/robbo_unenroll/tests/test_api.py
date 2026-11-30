# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (unenroll survey). See NOTICE at repository root.

"""Tests for the unenroll survey: what is saved, who may answer, the totals in the admin."""

import ddt
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from opaque_keys.edx.keys import CourseKey

from common.djangoapps.student.models import CourseEnrollment
from common.djangoapps.student.tests.factories import TEST_PASSWORD, UserFactory
from lms.djangoapps.robbo_unenroll.models import UnenrollAnswer
from openedx.core.djangoapps.content.course_overviews.tests.factories import CourseOverviewFactory
from openedx.core.djangolib.testing.utils import skip_unless_lms

OTHER_COURSE = CourseKey.from_string('course-v1:Robbo+Other+2026')
# The test settings have no cache at all; on the sites the default cache is Redis.
LOCAL_CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'robbo_unenroll'}}


@ddt.ddt
@skip_unless_lms
class UnenrollSurveyTest(TestCase):
    """POST /api/robbo/v1/unenroll-survey."""

    def setUp(self):
        super().setUp()
        self.addCleanup(cache.clear)
        self.course_key = CourseOverviewFactory.create().id
        self.learner = UserFactory.create()
        self.enrollment = CourseEnrollment.enroll(self.learner, self.course_key)
        self.client.login(username=self.learner.username, password=TEST_PASSWORD)

    def answer(self, reason='time', course_id=None):
        return self.client.post(
            reverse('robbo_unenroll:save_answer'),
            {'reason': reason, 'course_id': str(course_id or self.course_key)},
        )

    def test_answer_is_saved_without_the_learner(self):
        response = self.answer()
        assert response.status_code == 200
        assert response.json() == {'saved': True}
        row = UnenrollAnswer.objects.get()
        assert (row.course_id, row.reason, row.day) == (self.course_key, 'time', timezone.localdate())
        assert {field.name for field in UnenrollAnswer._meta.get_fields()} == {'id', 'course_id', 'reason', 'day'}

    @ddt.data(*[reason for reason, _label in UnenrollAnswer.REASONS])
    def test_every_option_is_accepted(self, reason):
        assert self.answer(reason).json() == {'saved': True}

    def test_answer_after_the_enrollment_is_cancelled(self):
        # The dashboard sends the answer and the cancellation at once, in any order.
        CourseEnrollment.unenroll(self.learner, self.course_key, skip_refund=True)
        assert self.answer().json() == {'saved': True}

    @override_settings(CACHES=LOCAL_CACHES)
    def test_repeated_answer_is_not_counted(self):
        self.client.login(username=self.learner.username, password=TEST_PASSWORD)
        self.answer('time')
        assert self.answer('easy').json() == {'saved': False}
        assert UnenrollAnswer.objects.count() == 1

    def test_answers_of_two_learners(self):
        self.answer()
        other = UserFactory.create()
        CourseEnrollment.enroll(other, self.course_key)
        self.client.login(username=other.username, password=TEST_PASSWORD)
        assert self.answer().json() == {'saved': True}
        assert UnenrollAnswer.objects.count() == 2

    @ddt.data('', 'own words: my name is Anna', 'TIME')
    def test_free_text_is_refused(self, reason):
        assert self.answer(reason).status_code == 400
        assert not UnenrollAnswer.objects.exists()

    def test_invalid_course(self):
        assert self.answer(course_id='not-a-course').status_code == 400

    def test_never_enrolled(self):
        assert self.answer(course_id=CourseOverviewFactory.create(id=OTHER_COURSE).id).status_code == 403
        assert not UnenrollAnswer.objects.exists()

    def test_guest(self):
        self.client.logout()
        assert self.answer().status_code == 401

    def test_get_is_not_allowed(self):
        assert self.client.get(reverse('robbo_unenroll:save_answer')).status_code == 405

    def test_answer_of_a_not_activated_account(self):
        self.learner.is_active = False
        self.learner.save()
        assert self.answer().json() == {'saved': True}


@skip_unless_lms
class UnenrollAnswerAdminTest(TestCase):
    """The admin list: read-only, with totals of the filtered rows."""

    def setUp(self):
        super().setUp()
        self.course_key = CourseOverviewFactory.create().id
        for reason in ('time', 'time', 'easy'):
            UnenrollAnswer.objects.create(course_id=self.course_key, reason=reason)
        admin = UserFactory.create(is_staff=True, is_superuser=True)
        self.client.login(username=admin.username, password=TEST_PASSWORD)
        self.url = reverse('admin:robbo_unenroll_unenrollanswer_changelist')

    def totals(self, **params):
        response = self.client.get(self.url, params)
        assert response.status_code == 200
        return [(row['label'], row['total']) for row in response.context_data['robbo_totals']]

    def test_totals(self):
        assert self.totals() == [('Нет времени', 2), ('Слишком простой материал', 1)]

    def test_totals_follow_the_filter(self):
        assert self.totals(reason__exact='easy') == [('Слишком простой материал', 1)]

    def test_search_by_course(self):
        UnenrollAnswer.objects.create(
            course_id=CourseOverviewFactory.create(id=OTHER_COURSE).id, reason='goals',
        )
        assert self.totals(q='course-v1:Robbo+Other+2026') == [('Не поможет достичь целей', 1)]
        assert self.totals(q='Robbo+Oth') == [('Не поможет достичь целей', 1)]

    def test_read_only(self):
        assert self.client.get(reverse('admin:robbo_unenroll_unenrollanswer_add')).status_code == 403
