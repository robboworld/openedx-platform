# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""
Service API for the ROBBO personal account (LK): its server creates the LMS users of kid accounts
(class sign-in: a teacher types the names, a child signs in on the LK class page with pictures or a
QR card) here, instead of inserting rows into auth_user itself. So the LK MySQL account needs no
INSERT on auth_user: with it, the LK account could insert a superuser. Everyone else registers in
the LMS; the LK has no sign-up of its own.

Callers: users named in ROBBO_LK_ACCOUNTS_SERVICE_USERS (empty = the API is off), authenticated
with an OAuth2 client-credentials token (JWT or plain Bearer): the LK service account lk_service.

    POST /api/robbo/v1/lk/accounts/service/kids/   {"username", "email", "name"}
    201  {"id", "username", "email"}
    409  {"error": "username_exists" | "email_exists"}
    400  {"error": "invalid", "field": "username" | "email" | "name", "message"}

A kid account is active at once, has no usable password (nobody can sign in to the LMS with it) and
is never staff or superuser; no email is sent. The email must be in ROBBO_LK_KID_EMAIL_DOMAIN
(default kids.robbo.invalid, a domain that receives no mail): even with the service token, nobody
can create an account for a real mailbox here. The name is what the teacher typed: no three-word
rule, only no markup or links.
"""
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from edx_rest_framework_extensions.auth.jwt.authentication import JwtAuthentication
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from common.djangoapps.student.helpers import AccountValidationError
from common.djangoapps.student.models import UserProfile
from openedx.core.djangoapps.user_api.accounts.api import (
    get_email_existence_validation_error,
    get_email_validation_error,
    get_username_existence_validation_error,
    get_username_validation_error,
)
from openedx.core.lib.api.authentication import BearerAuthentication

log = logging.getLogger(__name__)
User = get_user_model()

DEFAULT_KID_EMAIL_DOMAIN = 'kids.robbo.invalid'
MAX_NAME_LENGTH = 255


def service_users():
    return set(getattr(settings, 'ROBBO_LK_ACCOUNTS_SERVICE_USERS', ()) or ())


def kid_email_domain():
    return (getattr(settings, 'ROBBO_LK_KID_EMAIL_DOMAIN', '') or DEFAULT_KID_EMAIL_DOMAIN).lower()


class IsLKAccountsService(BasePermission):
    """Only the configured service accounts (the LK server)."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and user.username in service_users())


def _invalid(field, message):
    return Response({'error': 'invalid', 'field': field, 'message': str(message)},
                    status=status.HTTP_400_BAD_REQUEST)


def _conflict(error):
    return Response({'error': error}, status=status.HTTP_409_CONFLICT)


def _text(data, key):
    value = data.get(key)
    return value.strip() if isinstance(value, str) else ''


def _email_error(email):
    error = get_email_validation_error(email)
    if error:
        return error
    if email.rpartition('@')[2].lower() != kid_email_domain():
        return f'A kid account email must be in {kid_email_domain()}.'
    return ''


def _name_error(name):
    if not name:
        return 'Name is required.'
    if len(name) > MAX_NAME_LENGTH or '<' in name or '>' in name or '://' in name:
        return 'Enter a valid name.'
    return ''


class KidsView(APIView):
    """Create the LMS user (and its profile) of one LK kid account."""
    authentication_classes = (JwtAuthentication, BearerAuthentication)
    permission_classes = (IsLKAccountsService,)

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        username, email, name = _text(data, 'username'), _text(data, 'email'), _text(data, 'name')

        for field, error in (
            ('username', get_username_validation_error(username)),
            ('email', _email_error(email)),
            ('name', _name_error(name)),
        ):
            if error:
                return _invalid(field, error)

        if get_username_existence_validation_error(username):
            return _conflict('username_exists')
        if get_email_existence_validation_error(email) or User.objects.filter(email__iexact=email).exists():
            return _conflict('email_exists')

        try:
            with transaction.atomic():
                user = User(username=username, email=email, is_active=True, is_staff=False, is_superuser=False)
                user.set_unusable_password()
                user.save()
                UserProfile.objects.create(user=user, name=name)
        except AccountValidationError as error:
            # A retired username or email (student.signals.receivers.on_user_updated).
            return _conflict('email_exists' if error.field == 'email' else 'username_exists')
        except IntegrityError:
            # The same username created at the same moment.
            return _conflict('username_exists')

        log.info('robbo_lk_accounts: created kid account %s', user.id)
        return Response({'id': user.id, 'username': user.username, 'email': user.email},
                        status=status.HTTP_201_CREATED)
