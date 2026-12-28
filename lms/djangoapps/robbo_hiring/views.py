# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""HTTP boundary for the isolated hiring integration."""

import json
from pathlib import Path
from uuid import UUID, uuid4

from django.contrib.admin.views.decorators import staff_member_required
from django.db import DatabaseError, transaction
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_GET
from pymongo.errors import PyMongoError
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from xmodule.modulestore.exceptions import ItemNotFoundError

from .auth import HiringAuthentication, HiringThrottle, InvitationThrottle
from .models import Change, RequestAudit
from .registry import courses, groups, register, working_course
from .results import absolute_url, completion_percent
from .serializers import ChangesSerializer, InvitationSerializer, PageSerializer, course_key
from .sync import reconcile

ERRORS = {
    400: 'invalid_request', 401: 'invalid_token', 403: 'forbidden', 404: 'not_found',
    405: 'method_not_allowed', 406: 'not_acceptable', 409: 'invitation_conflict',
    415: 'unsupported_media_type', 429: 'rate_limited', 503: 'temporarily_unavailable',
}


def _caddy_request_id(request):
    """The Tutor proxy overwrites both headers and adds its UUID to every response."""
    if request.headers.get('X-Forwarded-Port') not in ('80', '443'):
        return None
    raw = request.headers.get('X-Request-ID', '')
    try:
        trace = UUID(raw)
    except ValueError:
        return None
    return trace if str(trace) == raw else None


@method_decorator(transaction.non_atomic_requests, name='dispatch')
class HiringView(APIView):
    authentication_classes = (HiringAuthentication,)
    permission_classes = (IsAuthenticated,)
    throttle_classes = (HiringThrottle,)
    renderer_classes = (JSONRenderer,)
    parser_classes = (JSONParser,)
    http_method_names = ['get', 'post']
    swagger_schema = None  # The contractor schema is deliberately separate from the public LMS API.
    page_serializer = PageSerializer
    course = ''
    count = 0

    def handle_exception(self, exc):
        # The write methods use explicit transactions. DRF's default exception
        # handler rolls back the outer request, including the failed-request audit.
        if isinstance(exc, (DatabaseError, PyMongoError, ItemNotFoundError)):
            return Response(status=503)
        if isinstance(exc, APIException):
            response = Response(status=exc.status_code)
            if exc.status_code == 401:
                response['WWW-Authenticate'] = 'JWT'
            if getattr(exc, 'wait', None) is not None:
                response['Retry-After'] = str(max(1, exc.wait))
            return response
        return super().handle_exception(exc)

    def finalize_response(self, request, response, *args, **kwargs):
        proxy_id = _caddy_request_id(request)
        trace = proxy_id or uuid4()
        try:
            with transaction.atomic():
                RequestAudit.objects.create(
                    request_id=trace, application_id=getattr(request, 'hiring_application_id', None),
                    operation=self.__class__.__name__, status=response.status_code,
                    course=self.course, count=self.count,
                )
        except DatabaseError:
            response = Response(status=503)
        if response.status_code >= 400:
            response.data = {'code': ERRORS.get(response.status_code, 'error'), 'request_id': str(trace)}
        if proxy_id is None:
            response['X-Request-ID'] = str(trace)
        response['Cache-Control'] = 'no-store'
        return super().finalize_response(request, response, *args, **kwargs)

    def pagination(self, request):
        serializer = self.page_serializer(data=request.query_params)
        if set(request.query_params) - set(serializer.fields) or any(
            len(values) != 1 for _, values in request.query_params.lists()
        ):
            raise ValidationError()
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def page(self, rows, params, serialize):
        items = rows[:params['limit']]
        self.count = len(items)
        return Response({
            'results': [serialize(row) for row in items],
            'next_after': items[-1].pk if items else params['after'],
            'has_more': len(rows) > len(items),
        })


class Courses(HiringView):
    def get(self, request):
        params = self.pagination(request)
        pairs = courses(request.auth)
        allowed = {run.pk: course for run, course in pairs}
        runs = [run for run, _ in pairs if run.pk > params['after']]
        return self.page(runs, params, lambda run: {
            'course_id': str(run.course_id), 'name': allowed[run.pk].display_name or str(run.course_id),
        })


class Groups(HiringView):
    def get(self, request, course_id):
        params = self.pagination(request)
        _, course = working_course(request.auth, course_key(course_id))
        self.course = str(course.id)
        links = list(groups(course).filter(pk__gt=params['after'])[:params['limit'] + 1])
        return self.page(links, params, lambda link: {
            'group': link.cohort.name,
            'join_url': absolute_url(reverse('robbo_groups:join', args=[link.code])),
        })


class Invitations(HiringView):
    throttle_classes = (InvitationThrottle,)

    @transaction.atomic
    def post(self, request):
        serializer = InvitationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        run, course = working_course(request.auth, serializer.validated_data['course_id'], lock=True)
        self.course = str(course.id)
        item, created = register(run, course, serializer.validated_data)
        self.count = 1
        return Response({'candidate_id': item.candidate_id, 'status': 'registered'}, status=201 if created else 200)


class Members(HiringView):
    def get(self, request, course_id):
        params = self.pagination(request)
        with transaction.atomic():
            run, course = working_course(request.auth, course_key(course_id), lock=True)
            self.course = str(course.id)
            eligible, results = reconcile(run, course)
        active = [item for item in eligible if item.is_active and item.pk > params['after']]

        def member(item):
            return {
                'candidate_id': item.candidate_id, 'group': item.group,
                'enrolled_at': item.enrolled_at, 'is_active': True,
                'completion_percent': completion_percent(item.learner, course),
                **results[item.learner_id],
            }

        return self.page(active, params, member)


class Changes(HiringView):
    page_serializer = ChangesSerializer

    @transaction.atomic
    def get(self, request):
        params = self.pagination(request)
        run, course = working_course(request.auth, course_key(params['course_id']), lock=True)
        self.course = str(course.id)
        eligible, _ = reconcile(run, course)
        rows = list(Change.objects.filter(
            invitation__in=eligible, pk__gt=params['after'],
        ).select_related('invitation').order_by('pk')[:params['limit'] + 1])
        return self.page(rows, params, lambda row: {
            'id': row.pk, 'candidate_id': row.invitation.candidate_id,
            'status': row.status, 'occurred_at': row.occurred_at,
        })


@staff_member_required
@require_GET
def schema(request):
    return JsonResponse(json.loads(Path(__file__).with_name('openapi.json').read_text(encoding='utf-8')))


@staff_member_required
@require_GET
def swagger(request):
    return render(request, 'drf-yasg/swagger-ui.html', {
        'title': 'РОББО · HR API v1',
        'swagger_settings': json.dumps({
            'url': reverse('robbo_hiring:schema'), 'validatorUrl': None, 'persistAuth': False,
            'fetchSchemaWithQuery': False, 'supportedSubmitMethods': [],
        }),
        'oauth2_config': '{}',
    })
