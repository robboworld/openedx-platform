# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Service API for the LK server: kid accounts (service_api.py)."""
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from common.djangoapps.student.models import UserProfile
from common.djangoapps.student.tests.factories import UserFactory
from openedx.core.djangoapps.oauth_dispatch.tests.factories import AccessTokenFactory, ApplicationFactory

User = get_user_model()

KID = {'username': 'k-abcdefghij', 'email': 'k-abcdefghij@kids.robbo.invalid', 'name': 'Маша'}


@override_settings(ROBBO_LK_ACCOUNTS_SERVICE_USERS=['lk_service'])
class KidsApiTest(APITestCase):

    def setUp(self):
        super().setUp()
        self.service = UserFactory(username='lk_service')
        self.url = reverse('robbo_lk_accounts:service_kids')

    def auth(self, user):
        token = AccessTokenFactory(user=user, application=ApplicationFactory(user=user))
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.token}')

    def post(self, **overrides):
        return self.client.post(self.url, {**KID, **overrides}, format='json')

    def test_only_service_users(self):
        self.assertEqual(self.post().status_code, 401)
        self.auth(UserFactory())
        self.assertEqual(self.post().status_code, 403)
        self.assertFalse(User.objects.filter(username=KID['username']).exists())

    @override_settings(ROBBO_LK_ACCOUNTS_SERVICE_USERS=[])
    def test_off_without_setting(self):
        self.auth(self.service)
        self.assertEqual(self.post().status_code, 403)

    def test_creates_kid_without_usable_password(self):
        self.auth(self.service)
        response = self.post(password='ignored1', is_staff=True, is_superuser=True)
        self.assertEqual(response.status_code, 201, response.content)
        user = User.objects.get(id=response.json()['id'])
        self.assertEqual((user.username, user.email), (KID['username'], KID['email']))
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertFalse(user.has_usable_password())
        self.assertEqual(UserProfile.objects.get(user=user).name, 'Маша')

    def test_only_kid_email_domain(self):
        self.auth(self.service)
        response = self.post(email='someone@example.com')
        self.assertEqual((response.status_code, response.json()['field']), (400, 'email'))
        with override_settings(ROBBO_LK_KID_EMAIL_DOMAIN='kids.example.test'):
            self.assertEqual(self.post().status_code, 400)
            self.assertEqual(self.post(email='k-abcdefghij@kids.example.test').status_code, 201)

    def test_conflicts(self):
        UserFactory(username='taken', email='K-Taken@Kids.Robbo.Invalid')
        self.auth(self.service)
        response = self.post(username='taken', email='k-other@kids.robbo.invalid')
        self.assertEqual((response.status_code, response.json()['error']), (409, 'username_exists'))
        response = self.post(email='k-taken@kids.robbo.invalid')
        self.assertEqual((response.status_code, response.json()['error']), (409, 'email_exists'))

    def test_invalid_fields(self):
        self.auth(self.service)
        for overrides, field in (
            ({'username': 'bad name!'}, 'username'),
            ({'email': 'not-an-email'}, 'email'),
            ({'name': ''}, 'name'),
            ({'name': '<b>Маша</b>'}, 'name'),
        ):
            response = self.post(**overrides)
            self.assertEqual(response.status_code, 400, (overrides, response.content))
            self.assertEqual(response.json()['field'], field, overrides)
        self.assertFalse(User.objects.filter(username=KID['username']).exists())
