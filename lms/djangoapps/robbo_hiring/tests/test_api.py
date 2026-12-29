# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Synthetic integration tests through the LMS token endpoint, URLs and real database models."""

import json
from base64 import b64encode
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import UUID, uuid4

from completion.models import BlockCompletion
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.db import OperationalError
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from jsonschema import Draft4Validator, FormatChecker
from oauth2_provider.models import Application
from opaque_keys.edx.keys import CourseKey
from rest_framework.test import APIClient
from xblock.completable import XBlockCompletionMode

from common.djangoapps.student.models import CourseAccessRole, CourseEnrollment, UserProfile
from lms.djangoapps.certificates.models import GeneratedCertificate
from lms.djangoapps.course_api.blocks.transformers.block_completion import BlockCompletionTransformer
from lms.djangoapps.course_blocks.usage_info import CourseUsageInfo
from lms.djangoapps.grades.models import PersistentCourseGrade
from lms.djangoapps.robbo_groups.models import GroupInvite
from openedx.core.djangoapps.content.block_structure.factory import BlockStructureFactory
from openedx.core.djangoapps.content.block_structure.tests.helpers import MockModulestoreFactory
from openedx.core.djangoapps.content.course_overviews.models import CourseOverview
from openedx.core.djangoapps.course_groups.models import CohortMembership, CourseUserGroup
from openedx.core.djangoapps.oauth_dispatch.models import ApplicationAccess, RestrictedApplication
from openedx.core.djangoapps.safe_sessions.middleware import SafeSessionMiddleware

from ..models import INVITE, ORG_FILTER, READ, Change, HiringClient, HiringCourse, Invitation, RequestAudit
from ..results import completion_percent

ROOT = '/api/robbo/v1/hiring/'
USER = get_user_model()


@override_settings(
    CACHES={**settings.CACHES, 'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    LMS_ROOT_URL='https://lms.example.org',
)
class HiringAPITests(TestCase):
    def setUp(self):
        cache.clear()
        self.api = APIClient()
        self.service = self.user('service')
        self.app, self.secret = self.application()
        self.integration = HiringClient.objects.create(application=self.app, enabled=True)
        self.key = CourseKey.from_string('course-v1:RobboHR+Teaching+2026')
        self.run = self.create_run(self.key)
        self.group = CourseUserGroup.objects.create(course_id=self.key, name='Казань', group_type='cohort')
        self.link = GroupInvite.objects.create(cohort=self.group)
        self.payload = {
            'candidate_id': 'hr-001', 'email': 'Applicant@example.org', 'course_id': str(self.key),
            'group': self.group.name, 'invited_at': timezone.now().isoformat(),
        }
        self.members = f'{ROOT}courses/{self.key}/members/'
        self.token()

    def user(self, username, **kwargs):
        account = USER(username=username, email=f'{username}@example.org', **kwargs)
        USER.objects.bulk_create([account])
        return USER.objects.get(username=username)

    def application(self):
        secret = uuid4().hex
        app = Application.objects.create(
            user=self.service, name='test-hr', client_secret=secret, client_type=Application.CLIENT_CONFIDENTIAL,
            authorization_grant_type=Application.GRANT_CLIENT_CREDENTIALS,
        )
        RestrictedApplication.objects.create(application=app)
        ApplicationAccess.objects.create(application=app, scopes=[READ, INVITE], filters=[ORG_FILTER])
        return app, secret

    def token(self, scopes=(READ, INVITE), application=None):
        app, secret = application or (self.app, self.secret)
        cache.clear()  # The LMS test settings allow only two token requests per minute.
        self.api.credentials()
        basic = b64encode(f'{app.client_id}:{secret}'.encode()).decode()
        response = self.api.post(
            reverse('access_token'),
            urlencode({'grant_type': 'client_credentials', 'token_type': 'jwt', 'scope': ' '.join(scopes)}),
            content_type='application/x-www-form-urlencoded', HTTP_AUTHORIZATION=f'Basic {basic}', secure=True,
        )
        self.assertEqual(response.status_code, 200)
        self.api.credentials(HTTP_AUTHORIZATION='JWT ' + response.json()['access_token'])

    def create_run(self, key, kind=HiringCourse.Kind.WORKING):
        CourseOverview.objects.bulk_create([CourseOverview(
            id=key, org=key.org, version=1, display_name='Педагоги', lowest_passing_grade='0.7',
            _location=key.make_usage_key('course', 'course'),
        )])
        return HiringCourse.objects.create(client=self.integration, course_id=key, kind=kind)

    def post(self, **fields):
        return self.api.post(ROOT + 'invitations/', {**self.payload, **fields}, format='json')

    def changes(self, **params):
        return self.api.get(ROOT + 'changes/', {'course_id': str(self.key), **params})

    def enroll(self, user, group=None):
        CourseEnrollment.objects.bulk_create([CourseEnrollment(user=user, course_id=self.key, mode='honor')])
        CohortMembership.objects.bulk_create([CohortMembership(
            user=user, course_id=self.key, course_user_group=group or self.group,
        )])

    def test_oauth_and_catalog(self):
        response = self.api.get(ROOT + 'courses/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['results'], [{'course_id': str(self.key), 'name': 'Педагоги'}])
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertTrue(RequestAudit.objects.filter(
            request_id=response['X-Request-ID'], status=200, count=1, application_id=self.app.pk,
        ).exists())
        links = self.api.get(f'{ROOT}courses/{self.key}/groups/').json()['results']
        self.assertEqual(links, [{'group': 'Казань', 'join_url': f'https://lms.example.org/join/{self.link.code}'}])

    def test_proxy_supplies_the_only_request_id_for_success_and_error(self):
        for client, port, status in ((self.api, '443', 200), (APIClient(), '80', 401)):
            with self.subTest(status=status):
                trace = str(uuid4())
                response = client.get(
                    ROOT + 'courses/', HTTP_X_FORWARDED_PORT=port, HTTP_X_REQUEST_ID=trace,
                )
                self.assertEqual(response.status_code, status)
                # Caddy writes this header on the way out, including on 401.
                self.assertNotIn('X-Request-ID', response.headers)
                self.assertTrue(RequestAudit.objects.filter(request_id=trace, status=status).exists())
                if status == 401:
                    self.assertEqual(response.json(), {'code': 'invalid_token', 'request_id': trace})

    def test_direct_and_malformed_requests_get_a_fresh_audited_uuid(self):
        supplied = str(uuid4())
        seen = set()
        for headers in (
            {}, {'HTTP_X_REQUEST_ID': supplied}, {'HTTP_X_FORWARDED_PORT': '443'},
            {'HTTP_X_FORWARDED_PORT': '443', 'HTTP_X_REQUEST_ID': 'deadbeef'},
            {'HTTP_X_FORWARDED_PORT': '443', 'HTTP_X_REQUEST_ID': supplied + ', ' + supplied},
        ):
            with self.subTest(headers=headers):
                response = APIClient().get(ROOT + 'courses/', **headers)
                self.assertEqual(response.status_code, 401)
                trace = response['X-Request-ID']
                self.assertEqual(str(UUID(trace)), trace)
                self.assertNotEqual(trace, supplied)
                self.assertNotIn(trace, seen)
                seen.add(trace)
                self.assertEqual(response.json()['request_id'], trace)
                self.assertTrue(RequestAudit.objects.filter(request_id=trace, status=401).exists())

    def test_register_and_read(self):
        self.assertEqual(self.post().status_code, 201)
        self.assertFalse(CourseEnrollment.objects.exists())
        self.assertEqual(self.changes().json()['results'], [])
        user = self.user('applicant')
        self.enroll(user)
        self.assertEqual(self.changes().json()['results'][0]['status'], 'enrolled')
        with patch('lms.djangoapps.robbo_hiring.views.completion_percent', return_value=50):
            item = self.api.get(self.members).json()['results'][0]
        self.assertEqual(item['candidate_id'], 'hr-001')
        self.assertIsNone(item['grade_percent'])
        self.assertIsNone(item['passed'])
        self.assertEqual(item['completion_percent'], 50)
        self.assertEqual(item['certificate_status'], 'not_issued')
        self.assertNotIn('email', item)

    def test_scopes_and_live_revocation(self):
        self.token((READ,))
        self.assertEqual(self.post().status_code, 403)
        self.token((INVITE,))
        self.assertEqual(self.api.get(self.members).status_code, 403)
        self.assertEqual(self.post().status_code, 201)
        self.token()
        ApplicationAccess.objects.filter(application=self.app).update(scopes=[READ])
        self.assertEqual(self.post().status_code, 403)
        self.assertEqual(self.api.get(self.members).status_code, 200)
        ApplicationAccess.objects.filter(application=self.app).update(filters=[])
        self.assertEqual(self.api.get(self.members).status_code, 403)
        ApplicationAccess.objects.filter(application=self.app).update(filters=[ORG_FILTER])
        HiringClient.objects.filter(pk=self.integration.pk).update(enabled=False)
        self.assertEqual(self.api.get(self.members).status_code, 403)

    def test_other_client_same_service_account(self):
        other = self.application()
        self.token(application=other)
        self.assertEqual(self.api.get(self.members).status_code, 403)
        HiringClient.objects.create(application=other[0], enabled=True)
        self.assertEqual(self.api.get(ROOT + 'courses/').json()['results'], [])
        self.assertEqual(self.api.get(self.members).status_code, 404)
        self.assertEqual(self.post().status_code, 404)

    def test_no_session_bearer_or_expired_token(self):
        self.api.credentials()
        self.api.force_login(self.service)
        SafeSessionMiddleware.update_with_safe_session_cookie(self.api.cookies, self.service.pk)
        self.assertEqual(self.api.get(self.members).status_code, 401)
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION='Bearer invalid')
        self.assertEqual(self.api.get(self.members).status_code, 401)
        self.api.credentials(HTTP_AUTHORIZATION='JWT invalid')
        self.assertEqual(self.api.get(self.members).status_code, 401)
        with patch('openedx.core.djangoapps.oauth_dispatch.jwt.time', return_value=100):
            self.token()
        self.assertEqual(self.api.get(self.members).status_code, 401)

    def test_course_and_group_visibility(self):
        for org, run, kind in (
            ('Other', 'foreign', 'working'), ('RobboHR', 'test', 'test'),
            ('RobboHR', 'service', 'service'), ('RobboHR', 'unknown', ''),
        ):
            key = CourseKey.from_string(f'course-v1:{org}+Teaching+{run}')
            self.create_run(key, kind)
            self.assertEqual(self.api.get(f'{ROOT}courses/{key}/members/').status_code, 404)
            self.assertEqual(self.post(course_id=str(key)).status_code, 404)
        self.assertEqual(len(self.api.get(ROOT + 'courses/').json()['results']), 1)
        GroupInvite.objects.update(is_active=False)
        self.assertEqual(self.api.get(f'{ROOT}courses/{self.key}/groups/').json()['results'], [])
        self.assertEqual(self.post().status_code, 400)
        self.assertEqual(self.changes(course_id='unknown').status_code, 404)

    def test_idempotency_validation_and_conflict(self):
        for invalid in (
            {'candidate_id': ''}, {'candidate_id': 42}, {'group': 'Другой город'},
            {'email': 'bad'}, {'invited_at': '2026-01-01'}, {'unexpected': 'extra'},
        ):
            self.assertEqual(self.post(**invalid).status_code, 400)
        self.assertEqual(self.post().status_code, 201)
        self.assertEqual(self.post(email='applicant@EXAMPLE.ORG').status_code, 200)
        self.assertEqual(self.post(candidate_id='another').status_code, 409)
        self.assertEqual(self.post(email='different@example.org').status_code, 409)
        self.assertEqual(RequestAudit.objects.filter(status=409, course=str(self.key), count=0).count(), 2)
        self.assertEqual(Invitation.objects.count(), 1)
        GroupInvite.objects.update(is_active=False)
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(Invitation.objects.get().email, 'applicant@example.org')

    def test_verified_email_group_and_staff_guards(self):
        self.post()
        user = self.user('applicant', is_active=False)
        self.enroll(user)
        self.assertEqual(self.changes().json()['results'], [])
        self.assertEqual(Invitation.objects.get().review, '')
        USER.objects.filter(pk=user.pk).update(is_active=True, is_staff=True)
        self.assertEqual(self.changes().json()['results'], [])
        self.assertEqual(Invitation.objects.get().review, 'staff')
        USER.objects.filter(pk=user.pk).update(is_staff=False)
        role = CourseAccessRole.objects.create(user=user, course_id=self.key, org=self.key.org, role='staff')
        self.assertEqual(self.changes().json()['results'], [])
        role.delete()
        other = CourseUserGroup.objects.create(course_id=self.key, name='Омск', group_type='cohort')
        CohortMembership.objects.update(course_user_group=other)
        self.assertEqual(self.changes().json()['results'], [])
        self.assertEqual(Invitation.objects.get().review, 'group')
        CohortMembership.objects.update(course_user_group=self.group)
        self.assertEqual(len(self.changes().json()['results']), 1)
        USER.objects.filter(pk=user.pk).update(email='new@example.org')
        self.assertEqual(self.changes().json()['results'], [])
        self.assertEqual(Invitation.objects.get().review, 'email')
        self.assertEqual(self.api.get(self.members).json()['results'], [])

    def test_existing_enrollment_requires_review(self):
        user = self.user('applicant')
        self.enroll(user)
        self.post()
        self.assertEqual(self.changes().json()['results'], [])
        self.assertEqual(Invitation.objects.get().review, 'early')
        Invitation.objects.update(allow_existing=True)
        self.assertEqual(len(self.changes().json()['results']), 1)

    def test_hourly_email_is_private_and_sent_only_once(self):
        coordinator = self.user('coordinator', is_staff=True, is_superuser=True)
        HiringCourse.objects.update(coordinator=coordinator)
        self.post(invited_at=(timezone.now() - timedelta(hours=25)).isoformat())
        for _ in range(2):
            call_command('sync_robbo_hiring', notify=True, stdout=StringIO())
        self.assertEqual(Invitation.objects.get().review, 'waiting')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('/admin/robbo_hiring/invitation/', mail.outbox[0].body)
        self.assertNotIn('applicant', mail.outbox[0].body.lower())
        self.assertNotIn('hr-001', mail.outbox[0].body)

    def test_history_pagination_and_replay(self):
        self.post()
        user = self.user('applicant')
        self.enroll(user)
        first = self.changes().json()
        cursor = first['next_after']
        enrollment = CourseEnrollment.objects.get(user=user, course_id=self.key)
        for enabled in (False, False, True):
            CourseEnrollment.history.create(
                id=enrollment.id, course_id=self.key, user_id=user.pk, history_type='~',
                history_date=timezone.now(), is_active=enabled,
            )
        page = self.changes(after=cursor, limit=1).json()
        self.assertTrue(page['has_more'])
        self.assertEqual(page, self.changes(after=cursor, limit=1).json())
        self.assertEqual(page['results'][0]['status'], 'withdrawn')
        self.assertEqual(set(page['results'][0]), {'candidate_id', 'status', 'id', 'occurred_at'})
        last = self.changes(after=page['next_after']).json()
        self.assertFalse(last['has_more'])
        self.assertEqual(last['results'][0]['status'], 'enrolled')
        self.assertEqual(self.changes(after=last['next_after']).json()['results'], [])
        self.assertEqual(Change.objects.count(), 3)
        CourseEnrollment.objects.update(is_active=False)
        CohortMembership.objects.all().delete()
        self.assertEqual(self.api.get(self.members).json()['results'], [])
        self.assertEqual(self.changes(after=last['next_after']).json()['results'][0]['status'], 'withdrawn')

    @patch('lms.djangoapps.robbo_hiring.views.completion_percent', return_value=None)
    def test_current_grade_and_certificate(self, _completion):
        self.post()
        user = self.user('applicant')
        self.enroll(user)
        PersistentCourseGrade.objects.bulk_create([PersistentCourseGrade(
            course_id=self.key, user_id=user.pk, percent_grade=0, passed_timestamp=timezone.now(),
        )])
        item = self.api.get(self.members).json()['results'][0]
        self.assertEqual(item['grade_percent'], 0)
        self.assertIs(item['passed'], False)
        PersistentCourseGrade.objects.update(percent_grade=0.76)
        GeneratedCertificate.objects.bulk_create([GeneratedCertificate(
            course_id=self.key, user=user, status='downloadable', verify_uuid=uuid4().hex,
        )])
        item = self.api.get(self.members).json()['results'][0]
        self.assertEqual(item['grade_percent'], 76)
        self.assertIs(item['passed'], True)
        self.assertEqual(item['certificate_status'], 'issued')
        self.assertIsNone(item['certificate_url'])
        self.assertEqual(Change.objects.last().status, 'updated')
        HiringCourse.objects.update(share_certificate_links=True)
        with patch('lms.djangoapps.robbo_hiring.results.has_html_certificates_enabled', return_value=True):
            item = self.api.get(self.members).json()['results'][0]
            self.assertTrue(item['certificate_url'].startswith('https://lms.example.org/'))
        GeneratedCertificate.objects.update(status='invalidated')
        item = self.api.get(self.members).json()['results'][0]
        self.assertEqual(item['certificate_status'], 'revoked')
        self.assertIsNone(item['certificate_url'])

    def test_no_silent_registry_failure_or_data_echo(self):
        with patch('lms.djangoapps.robbo_hiring.views.reconcile', side_effect=OperationalError('private')):
            response = self.changes()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {
            'code': 'temporarily_unavailable', 'request_id': response['X-Request-ID'],
        })
        self.assertEqual(self.changes(limit=101).status_code, 400)
        self.assertEqual(self.changes(after=-1).status_code, 400)
        self.assertEqual(self.changes(unexpected='private').status_code, 400)

    def test_quota_and_retry_after(self):
        with patch('lms.djangoapps.robbo_hiring.auth.HiringThrottle.rate', '1/hour'):
            self.assertEqual(self.api.get(ROOT + 'courses/').status_code, 200)
            limited = self.changes()
            self.assertEqual(limited.status_code, 429)
            self.assertGreater(int(limited['Retry-After']), 0)
            self.assertEqual(self.post().status_code, 201)

    def test_pagination_for_three_hundred_and_uninvited_learner(self):
        names = [f'person-{n:03}' for n in range(300)]
        Invitation.objects.bulk_create([
            Invitation(run=self.run, candidate_id=name, email=f'{name}@example.org',
                       group=self.group.name, group_id=self.group.id, invited_at=timezone.now())
            for name in names
        ])
        USER.objects.bulk_create([USER(username=name, email=f'{name}@example.org') for name in names])
        users = list(USER.objects.filter(username__in=names))
        CourseEnrollment.objects.bulk_create([
            CourseEnrollment(user=user, course_id=self.key, mode='honor') for user in users
        ])
        CohortMembership.objects.bulk_create([
            CohortMembership(user=user, course_id=self.key, course_user_group=self.group) for user in users
        ])
        self.enroll(self.user('not-in-hr'))
        for url, params in ((self.members, {}), (ROOT + 'changes/', {'course_id': str(self.key)})):
            cursor = 0
            seen = []
            for index in range(3):
                with patch('lms.djangoapps.robbo_hiring.views.completion_percent', return_value=25):
                    response = self.api.get(url, {**params, 'after': cursor})
                self.assertEqual(response.status_code, 200)
                page = response.json()
                self.assertEqual(len(page['results']), 100)
                self.assertEqual(page['has_more'], index < 2)
                self.assertGreater(page['next_after'], cursor)
                cursor = page['next_after']
                seen.extend(item['candidate_id'] for item in page['results'])
            self.assertCountEqual(seen, names)
        self.assertEqual(Change.objects.count(), 300)

    @patch('lms.djangoapps.robbo_hiring.results.get_course_blocks_completion_summary')
    def test_completion_and_activity(self, summary):
        self.post()
        learner = self.user('applicant')
        self.enroll(learner)
        BlockCompletion.objects.bulk_create([BlockCompletion(
            user=learner, context_key=self.key, block_key=self.key.make_usage_key('video', 'one'),
            block_type='video', completion=1.0,
        )])
        summary.return_value = {'complete_count': 1, 'incomplete_count': 1, 'locked_count': 1}
        result = self.api.get(self.members).json()['results'][0]
        self.assertEqual(result['completion_percent'], 33)
        self.assertIsNotNone(result['last_activity_at'])
        summary.assert_called_once_with(self.key, learner)

    @patch('lms.djangoapps.robbo_hiring.results.get_course_blocks_completion_summary')
    def test_completion_matches_progress_tab_rounding(self, summary):
        learner = self.user('applicant')
        course = CourseOverview.objects.get(pk=self.key)
        for complete, incomplete, locked, expected in [
            (0, 0, 0, 0), (0, 3, 0, 0), (0, 0, 4, 0), (1, 7, 0, 13),
            (2, 0, 1, 67), (12, 6, 0, 67), (5, 0, 0, 100),
        ]:
            with self.subTest(complete=complete, incomplete=incomplete, locked=locked):
                summary.return_value = {
                    'complete_count': complete, 'incomplete_count': incomplete, 'locked_count': locked,
                }
                self.assertEqual(completion_percent(learner, course), expected)

    @patch('lms.djangoapps.courseware.courses.get_course_blocks')
    def test_completion_with_pending_open_assessments(self, blocks):
        """The LMS counts 12 of 18 units, even though 58 of 64 individual items are done."""
        self.post()
        learner = self.user('applicant')
        self.enroll(learner)
        root = self.key.make_usage_key('course', 'course')
        keys = [root, self.key.make_usage_key('chapter', 'ch'), self.key.make_usage_key('sequential', 'seq')]
        children = [[1], [2], []]
        units = [['html'], ['html']] + [['kinescope'], ['problem'] * 10, ['openassessment']] * 5
        units.append(['html', 'openassessment'])
        completed = []
        for index, kinds in enumerate(units):
            children[2].append(len(keys))
            keys.append(self.key.make_usage_key('vertical', str(index)))
            children.append(list(range(len(keys), len(keys) + len(kinds))))
            for kind in kinds:
                key = self.key.make_usage_key(kind, str(len(keys)))
                keys.append(key)
                children.append([])
                if kind != 'openassessment':
                    completed.append(BlockCompletion(
                        user=learner, context_key=self.key, block_key=key, block_type=kind, completion=1.0,
                    ))
        BlockCompletion.objects.bulk_create(completed)
        store = MockModulestoreFactory.create(children, keys.__getitem__)
        tree = BlockStructureFactory.create_from_modulestore(root, store)
        for key, child_ids in zip(keys, children):
            if child_ids:
                tree.override_xblock_field(key, 'completion_mode', XBlockCompletionMode.AGGREGATOR)
        BlockCompletionTransformer().transform(CourseUsageInfo(self.key, learner), tree)
        blocks.return_value = tree
        with patch('lms.djangoapps.courseware.courses.modulestore') as modulestore:
            modulestore.return_value.make_course_usage_key.return_value = root
            result = self.api.get(self.members).json()['results'][0]
        self.assertEqual(result['completion_percent'], 67)
        self.assertIsNone(result['grade_percent'])
        blocks.assert_called_once_with(learner, root, allow_start_dates_in_future=True, include_completion=True)

    def test_completion_matches_versioned_material_only_in_its_own_run(self):
        learner = self.user('applicant')
        other = self.user('other')
        root = self.key.make_usage_key('course', 'course')
        material = self.key.make_usage_key('html', 'intro')
        revision = self.key.for_branch('published').replace(version_guid='0123456789abcdef01234567')
        versioned = material.map_into_course(revision)
        foreign = material.map_into_course(revision.replace(run='other'))
        partial = revision.make_usage_key('video', 'partial')
        keys = [root, versioned, foreign, partial]
        store = MockModulestoreFactory.create([[1, 2, 3], [], [], []], keys.__getitem__)
        tree = BlockStructureFactory.create_from_modulestore(root, store)
        BlockCompletion.objects.bulk_create([
            BlockCompletion(user=learner, context_key=self.key, block_key=material, block_type='html', completion=1.0),
            BlockCompletion(user=learner, context_key=self.key, block_key=partial.map_into_course(self.key),
                            block_type='video', completion=0.5),
            BlockCompletion(user=other, context_key=self.key, block_key=partial.map_into_course(self.key),
                            block_type='video', completion=1.0),
        ])
        BlockCompletionTransformer().transform(CourseUsageInfo(self.key, learner), tree)
        self.assertEqual(BlockCompletionTransformer.get_block_completion(tree, versioned), 1.0)
        self.assertTrue(tree.get_xblock_field(versioned, 'complete'))
        self.assertTrue(tree.get_xblock_field(versioned, 'resume_block'))
        self.assertEqual(BlockCompletionTransformer.get_block_completion(tree, foreign), 0.0)
        self.assertFalse(tree.get_xblock_field(foreign, 'complete'))
        self.assertEqual(BlockCompletionTransformer.get_block_completion(tree, partial), 0.5)
        self.assertFalse(tree.get_xblock_field(partial, 'complete'))

    def test_swagger_and_response_contract(self):
        schema = json.loads(Path(__file__).parents[1].joinpath('openapi.json').read_text(encoding='utf-8'))
        self.assertEqual(self.api.get(ROOT + 'openapi.json').status_code, 302)
        admin = self.user('admin', is_staff=True, is_superuser=True)
        browser = APIClient()
        browser.force_login(admin)
        SafeSessionMiddleware.update_with_safe_session_cookie(browser.cookies, admin.pk)
        self.assertEqual(browser.get(ROOT + 'openapi.json').json(), schema)
        self.assertContains(browser.get(ROOT + 'docs/'), ROOT + 'openapi.json')

        # OpenAPI 2.0 uses x-nullable for optional values in otherwise required fields.
        for model in schema['definitions'].values():
            for field in model['properties'].values():
                if field.pop('x-nullable', False):
                    field['type'] = [field['type'], 'null']

        def validate(name, body):
            validator = Draft4Validator(
                {'definitions': schema['definitions'], '$ref': '#/definitions/' + name},
                format_checker=FormatChecker(),
            )
            validator.validate(body)

        validate('Invitation', self.payload)
        validate('Receipt', self.post().json())
        validate('Courses', self.api.get(ROOT + 'courses/').json())
        validate('Groups', self.api.get(f'{ROOT}courses/{self.key}/groups/').json())
        validate('Error', self.post(candidate_id='another').json())
        self.enroll(self.user('applicant'))
        with patch('lms.djangoapps.robbo_hiring.views.completion_percent', return_value=67):
            validate('Members', self.api.get(self.members).json())
        validate('Changes', self.changes().json())

    def test_assignment_then_withdrawal_before_first_poll(self):
        self.post()
        learner = self.user('applicant')
        UserProfile.objects.bulk_create([UserProfile(user=learner)])
        CourseEnrollment.objects.bulk_create([CourseEnrollment(user=learner, course_id=self.key, mode='honor')])
        with self.captureOnCommitCallbacks(execute=True):
            membership = CohortMembership.objects.create(
                user=learner, course_id=self.key, course_user_group=self.group,
            )
        membership.delete()
        CourseEnrollment.objects.update(is_active=False)
        events = self.changes().json()['results']
        self.assertEqual([event['status'] for event in events], ['enrolled', 'withdrawn'])
        self.assertEqual(self.api.get(self.members).json()['results'], [])

    def test_organisational_role_and_duplicate_email_are_private(self):
        self.post()
        user = self.user('Applicant')
        self.enroll(user)
        role = CourseAccessRole.objects.create(user=user, org=self.key.org, course_id=None, role='staff')
        self.assertEqual(self.changes().json()['results'], [])
        self.assertEqual(Invitation.objects.get().review, 'staff')
        role.delete()
        second = self.user('applicant-other')
        # MySQL's case-insensitive unique email index prevents persisting this ambiguous match.
        second.email = user.email.upper()
        with patch('lms.djangoapps.robbo_hiring.sync._users', return_value={user.email.lower(): [user, second]}):
            self.assertEqual(self.changes().json()['results'], [])
            self.assertEqual(self.api.get(self.members).json()['results'], [])
        self.assertEqual(Invitation.objects.get().review, 'email')

    def test_ordinary_application_and_global_staff_cannot_read(self):
        RestrictedApplication.objects.filter(application=self.app).delete()
        self.assertEqual(self.api.get(self.members).status_code, 403)
        RestrictedApplication.objects.create(application=self.app)
        USER.objects.filter(pk=self.service.pk).update(is_superuser=True)
        self.assertEqual(self.api.get(self.members).status_code, 403)

    def test_coordinator_sees_only_assigned_discrepancies(self):
        manager = self.user('coordinator', is_staff=True)
        other = self.user('another', is_staff=True)
        queue = admin.site._registry[Invitation]
        request = RequestFactory().get('/admin/robbo_hiring/invitation/')
        request.user = manager
        HiringCourse.objects.update(coordinator=manager)
        self.post()
        self.assertFalse(queue.get_queryset(request).exists())
        Invitation.objects.update(review='waiting')
        self.assertEqual(queue.get_queryset(request).count(), 1)
        request.user = other
        self.assertFalse(queue.get_queryset(request).exists())
        self.assertFalse(queue.has_add_permission(request))
        self.assertFalse(queue.has_delete_permission(request))

    def test_standard_token_without_hiring_scope_is_forbidden(self):
        self.token(('read',))
        self.assertEqual(self.api.get(ROOT + 'courses/').status_code, 403)
        self.assertEqual(self.post().status_code, 403)

    def test_audit_expiry_is_opt_in(self):
        self.api.get(ROOT + 'courses/')
        RequestAudit.objects.update(timestamp=timezone.now() - timedelta(days=91))
        self.post()
        call_command('sync_robbo_hiring', stdout=StringIO())
        self.assertEqual(RequestAudit.objects.count(), 2)
        call_command('sync_robbo_hiring', prune_audit=True, stdout=StringIO())
        self.assertEqual(RequestAudit.objects.count(), 1)
        self.assertEqual(Invitation.objects.count(), 1)
