# pylint: disable=abstract-method
"""
Course Home Course Metadata Serializers. Returns Course Metadata used for all
Course Home pages.

Modifications Copyright (C) 2026 Robbo. See NOTICE at repository root.
"""


from django.urls import reverse
from django.utils.translation import gettext as _
from rest_framework import serializers

from lms.djangoapps.course_home_api.serializers import VerifiedModeSerializer


class CourseTabSerializer(serializers.Serializer):
    """
    Serializer for the Course Home Tabs
    """
    tab_id = serializers.CharField()
    title = serializers.SerializerMethodField()
    url = serializers.SerializerMethodField()

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if data['tab_id'] == 'discussion':
            from lms.djangoapps.discussion.rest_api.report_counts import pending_reports
            count = pending_reports(self.context['request'].user, self.context['course'].id)
            if count is not None:
                data['pending_reports'] = count
        return data

    def get_title(self, tab):
        title = tab.title or tab.get('name', '')
        return _(title)  # pylint: disable=translation-of-non-string

    def get_url(self, tab):
        request = self.context.get('request')
        return request.build_absolute_uri(tab.link_func(self.context.get('course'), reverse))


class CourseModeSerrializer(serializers.Serializer):
    """
    Serializer for the Course Mode
    """
    slug = serializers.CharField()
    name = serializers.CharField()


class CourseHomeMetadataSerializer(VerifiedModeSerializer):
    """
    Serializer for the Course Home Course Metadata
    """
    celebrations = serializers.DictField()
    course_access = serializers.DictField()
    studio_access = serializers.BooleanField()
    course_id = serializers.CharField()
    is_enrolled = serializers.BooleanField()
    is_self_paced = serializers.BooleanField()
    is_staff = serializers.BooleanField()
    number = serializers.CharField()
    org = serializers.CharField()
    original_user_is_staff = serializers.BooleanField()
    start = serializers.DateTimeField()  # used for certain access denied errors
    tabs = CourseTabSerializer(many=True)
    title = serializers.CharField()
    username = serializers.CharField()
    user_timezone = serializers.CharField()
    can_view_certificate = serializers.BooleanField()
    course_modes = CourseModeSerrializer(many=True)
    is_new_discussion_sidebar_view_enabled = serializers.BooleanField()
    has_course_author_access = serializers.BooleanField()
    enrollment_mode = serializers.SerializerMethodField()
    # Robbo: what full access gives in this course — «paid_content», «certificate» (robbo_payments/pages.py),
    # for the Learning MFE «Полный доступ» tab
    robbo_full_access_includes = serializers.SerializerMethodField()

    def get_enrollment_mode(self, _):
        enrollment = self.context.get('enrollment')
        return getattr(enrollment, 'mode', None)

    def get_robbo_full_access_includes(self, data):
        from lms.djangoapps.robbo_payments.pages import full_access_includes  # pylint: disable=import-outside-toplevel
        return full_access_includes(data['course_id'])
