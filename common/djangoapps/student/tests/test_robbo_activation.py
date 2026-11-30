# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Enrolling oneself needs a confirmed email; being enrolled by somebody else does not."""

import json

import ddt
from django.test.utils import override_settings
from django.urls import reverse
from edx_toggles.toggles.testutils import override_waffle_switch

from common.djangoapps.course_modes.models import CourseMode
from common.djangoapps.course_modes.tests.factories import CourseModeFactory
from common.djangoapps.student.models import CourseEnrollment, CourseEnrollmentAllowed
from common.djangoapps.student.robbo_activation import ALLOW_UNCONFIRMED_EMAIL
from common.djangoapps.student.tests.factories import TEST_PASSWORD, StaffFactory, UserFactory
from lms.djangoapps.courseware.robbo_catalog import build_robbo_catalog_course_cards
from lms.djangoapps.robbo_groups import api as groups_api
from openedx.core.djangoapps.content.course_overviews.models import CourseOverview
from openedx.core.djangoapps.course_groups.cohorts import add_cohort
from openedx.core.djangoapps.course_groups.models import CourseCohort
from openedx.core.djangoapps.course_groups.tests.helpers import config_course_cohorts
from openedx.core.djangolib.testing.utils import skip_unless_lms
from xmodule.modulestore.tests.django_utils import ModuleStoreTestCase
from xmodule.modulestore.tests.factories import CourseFactory

API_KEY = 'test-api-key'


@skip_unless_lms
@ddt.ddt
class EnrollWithoutConfirmedEmailTest(ModuleStoreTestCase):
    """Every way a learner can enroll themselves."""

    def setUp(self):
        super().setUp()
        self.course = CourseFactory.create()
        self.course_key = self.course.id
        CourseModeFactory.create(course_id=self.course_key, mode_slug=CourseMode.HONOR)
        CourseModeFactory.create(course_id=self.course_key, mode_slug=CourseMode.AUDIT)
        self.learner = UserFactory.create()
        self.client.login(username=self.learner.username, password=TEST_PASSWORD)
        self.set_active(False)

    def set_active(self, is_active):
        self.learner.is_active = is_active
        self.learner.save()

    def enrolled(self, user=None):
        return CourseEnrollment.objects.filter(
            user=user or self.learner, course_id=self.course_key, is_active=True,
        ).exists()

    def change_enrollment(self, action='enroll'):
        return self.client.post(reverse('change_enrollment'), {
            'course_id': str(self.course_key), 'enrollment_action': action,
        })

    def enrollment_api(self, **extra):
        data = {'course_details': {'course_id': str(self.course_key)}, **extra.pop('data', {})}
        return self.client.post(
            reverse('courseenrollments'), json.dumps(data), content_type='application/json', **extra,
        )

    def baskets_api(self):
        return self.client.post(
            reverse('commerce_api:v0:baskets:create'), json.dumps({'course_id': str(self.course_key)}),
            content_type='application/json',
        )

    def choose_mode(self):
        return self.client.post(reverse('course_modes_choose', args=[str(self.course_key)]), {'honor_mode': '1'})

    @ddt.data(
        ('change_enrollment', 400), ('enrollment_api', 403), ('baskets_api', 403), ('choose_mode', 302),
    )
    @ddt.unpack
    def test_refused(self, way, status):
        assert getattr(self, way)().status_code == status
        assert not self.enrolled()

    @ddt.data('change_enrollment', 'enrollment_api', 'baskets_api', 'choose_mode')
    def test_allowed_with_a_confirmed_email(self, way):
        self.set_active(True)
        getattr(self, way)()
        assert self.enrolled()

    @ddt.data('change_enrollment', 'enrollment_api', 'baskets_api', 'choose_mode')
    def test_allowed_while_the_switch_is_on(self, way):
        with override_waffle_switch(ALLOW_UNCONFIRMED_EMAIL, active=True):
            getattr(self, way)()
        assert self.enrolled()

    def test_the_reason_is_told(self):
        assert b'Confirm your email first' in self.change_enrollment().content
        assert 'Confirm your email first' in self.enrollment_api().json()['message']
        basket = self.baskets_api().json()
        assert 'Confirm your email first' in basket['detail']
        about = reverse('about_course', args=[str(self.course_key)])
        assert basket['user_message_url'] == about
        self.assertRedirects(self.choose_mode(), about, fetch_redirect_response=False)

    def test_leaving_a_course(self):
        CourseEnrollment.enroll(self.learner, self.course_key)
        assert self.change_enrollment('unenroll').status_code == 200
        assert not self.enrolled()

    def test_enrolled_learner_may_choose_another_mode(self):
        CourseEnrollment.enroll(self.learner, self.course_key, mode=CourseMode.AUDIT)
        self.choose_mode()
        assert CourseEnrollment.enrollment_mode_for_user(self.learner, self.course_key) == (CourseMode.HONOR, True)

    def test_an_invited_email_still_has_to_be_confirmed(self):
        # Whoever registers with an invited address without owning it must not get into the course.
        CourseEnrollmentAllowed.objects.create(email=self.learner.email, course_id=self.course_key, auto_enroll=True)
        assert self.change_enrollment().status_code == 400
        self.set_active(True)
        assert self.enrolled()

    def test_staff_enrolls_the_learner(self):
        staff = StaffFactory(course_key=self.course_key)
        staff.is_staff = True
        staff.save()
        self.client.login(username=staff.username, password=TEST_PASSWORD)
        assert self.enrollment_api(data={'user': self.learner.username}).status_code == 200
        assert self.enrolled()

    @override_settings(EDX_API_KEY=API_KEY)
    def test_server_to_server_call(self):
        self.client.logout()
        response = self.enrollment_api(data={'user': self.learner.username}, HTTP_X_EDX_API_KEY=API_KEY)
        assert response.status_code == 200
        assert self.enrolled()

    def test_invite_link(self):
        config_course_cohorts(self.course, is_cohorted=True)
        cohort = add_cohort(self.course_key, 'Class Five-B', CourseCohort.MANUAL)
        invite = groups_api.issue_invite(cohort, StaffFactory(course_key=self.course_key))
        self.client.post(reverse('robbo_groups:join', args=[invite.code]))
        assert self.enrolled()

    def test_outline_tells_the_reason(self):
        url = reverse('course-home:outline-tab', args=[str(self.course_key)])
        alert = self.client.get(url).data['enroll_alert']
        assert not alert['can_enroll']
        assert 'Confirm your email first' in alert['extra_text']
        self.set_active(True)
        assert self.client.get(url).data['enroll_alert'] == {'can_enroll': True, 'extra_text': None}

    def catalog_card(self):
        request = self.client.get('/courses').wsgi_request
        request.user = self.learner
        overview = CourseOverview.get_from_id(self.course_key)
        return build_robbo_catalog_course_cards(request, [overview])[0]

    def test_catalog_card(self):
        assert 'cta_enroll' not in self.catalog_card()
        self.set_active(True)
        assert self.catalog_card()['cta_enroll']

    def test_catalog_card_of_an_enrolled_learner(self):
        CourseEnrollment.enroll(self.learner, self.course_key)
        card = self.catalog_card()
        assert card['is_enrolled']
        assert card['cta_label'] == 'Continue learning'  # courses: gettext, English in tests
