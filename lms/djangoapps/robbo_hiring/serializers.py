# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Strict wire format for invitation writes and cursor-based reads."""

import re
from datetime import timedelta

from django.utils import timezone
from opaque_keys import InvalidKeyError
from opaque_keys.edx.keys import CourseKey
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError


def course_key(value):
    try:
        key = CourseKey.from_string(value)
    except (InvalidKeyError, ValueError, TypeError) as exc:
        raise NotFound() from exc
    if not value.startswith('course-v1:') or str(key) != value:
        raise NotFound()
    return key


class PageSerializer(serializers.Serializer):
    after = serializers.IntegerField(min_value=0, max_value=2**63 - 1, default=0)
    limit = serializers.IntegerField(min_value=1, max_value=100, default=100)


class ChangesSerializer(PageSerializer):
    course_id = serializers.CharField(max_length=255, trim_whitespace=False)


class InvitationSerializer(serializers.Serializer):
    candidate_id = serializers.RegexField(r'^[A-Za-z0-9._:-]+\Z', max_length=100, trim_whitespace=False)
    email = serializers.EmailField(max_length=254)
    course_id = serializers.CharField(max_length=255, trim_whitespace=False)
    group = serializers.CharField(max_length=255, trim_whitespace=False)
    invited_at = serializers.DateTimeField(input_formats=['iso-8601'])

    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) != set(self.fields) or not all(
            isinstance(value, str) for value in data.values()
        ):
            raise ValidationError({'non_field_errors': ['invalid_request']})
        pattern = r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)'
        if not re.fullmatch(pattern, data['invited_at']):
            raise ValidationError({'invited_at': ['invalid_datetime']})
        return super().to_internal_value(data)

    def validate_email(self, value):
        return value.lower()

    def validate_course_id(self, value):
        return course_key(value)

    def validate_invited_at(self, value):
        if value > timezone.now() + timedelta(minutes=5):
            raise ValidationError()
        return value
