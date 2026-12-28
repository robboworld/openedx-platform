# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Access switches and a restricted coordinator queue, separate from the contractor API."""

from django.contrib import admin

from .models import HiringClient, HiringCourse, Invitation


@admin.register(HiringClient)
class HiringClientAdmin(admin.ModelAdmin):
    list_display = ('application', 'enabled')

    def get_readonly_fields(self, request, obj=None):
        return ('application',) if obj else ()


@admin.register(HiringCourse)
class HiringCourseAdmin(admin.ModelAdmin):
    list_display = ('course_id', 'client', 'kind', 'coordinator', 'share_certificate_links')
    list_filter = ('kind', 'client')
    raw_id_fields = ('coordinator',)

    def get_readonly_fields(self, request, obj=None):
        return ('client', 'course_id') if obj else ()


@admin.register(Invitation)
class InvitationAdmin(admin.ModelAdmin):
    list_display = ('candidate_id', 'run', 'group', 'invited_at', 'review', 'notified_at')
    list_filter = ('review',)
    readonly_fields = ('run', 'candidate_id', 'email', 'group', 'invited_at', 'registered_at', 'review', 'notified_at')
    fields = (*readonly_fields, 'allow_existing')
    actions = None

    def get_queryset(self, request):
        queue = super().get_queryset(request).exclude(review='').select_related('run')
        return queue if request.user.is_superuser else queue.filter(run__coordinator=request.user)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
