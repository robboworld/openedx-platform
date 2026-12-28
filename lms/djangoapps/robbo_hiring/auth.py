# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Service credentials only. Neither sessions nor user cookies authenticate HR requests."""

from edx_rest_framework_extensions.auth.jwt.decoder import get_asymmetric_only_jwt_decode_handler
from jwt import InvalidTokenError
from oauth2_provider.models import Application
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework.throttling import SimpleRateThrottle

from openedx.core.djangoapps.oauth_dispatch.models import RestrictedApplication

from .models import INVITE, ORG_FILTER, READ, HiringClient


class HiringAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return 'JWT'

    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if len(parts) != 2 or parts[0].lower() != b'jwt':
            raise AuthenticationFailed()
        try:
            claims = get_asymmetric_only_jwt_decode_handler(parts[1].decode('ascii'))
        except (InvalidTokenError, ValueError, UnicodeError) as exc:
            raise AuthenticationFailed() from exc

        app_id = claims.get('robbo_hiring_app')
        if isinstance(app_id, int):
            request.hiring_application_id = app_id
        scope = INVITE if request.method == 'POST' else READ
        if (
            not isinstance(app_id, int)
            or claims.get('grant_type') != Application.GRANT_CLIENT_CREDENTIALS
            or claims.get('is_restricted') is not True
            or claims.get('filters') != [ORG_FILTER]
            or scope not in claims.get('scopes', [])
        ):
            raise PermissionDenied()

        client = HiringClient.objects.select_related('application__user', 'application__access').filter(
            application_id=app_id, enabled=True,
            application__client_type=Application.CLIENT_CONFIDENTIAL,
            application__authorization_grant_type=Application.GRANT_CLIENT_CREDENTIALS,
            application__user__is_active=True, application__user__is_staff=False,
            application__user__is_superuser=False,
        ).first()
        if client is None or not RestrictedApplication.objects.filter(application_id=app_id).exists():
            raise PermissionDenied()
        access = getattr(client.application, 'access', None)
        if (
            client.application.user.username != claims.get('preferred_username')
            or not access or scope not in access.scopes or access.filters != [ORG_FILTER]
        ):
            raise PermissionDenied()
        return client.application.user, client


class HiringThrottle(SimpleRateThrottle):
    rate = '60/hour'

    def get_cache_key(self, request, view):
        return f'robbo-hiring:v1:{request.auth.application_id}:{request.method}'


class InvitationThrottle(HiringThrottle):
    # One write per candidate, independent from the hourly results poll.
    rate = '600/hour'
