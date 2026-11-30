# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (unenroll survey). See NOTICE at repository root.

"""Django admin of the survey answers, read-only: totals by reason for the filtered list on top."""

from django.contrib import admin
from django.db.models import Count

from .models import UnenrollAnswer


@admin.register(UnenrollAnswer)
class UnenrollAnswerAdmin(admin.ModelAdmin):
    """Search by the course id, filter by reason and day."""

    change_list_template = 'admin/robbo_unenroll/unenrollanswer/change_list.html'
    list_display = ('day', 'course_id', 'reason')
    list_filter = ('reason',)
    search_fields = ('course_id',)
    date_hierarchy = 'day'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context=extra_context)
        changelist = getattr(response, 'context_data', {}).get('cl')
        if changelist is not None:
            labels = dict(UnenrollAnswer.REASONS)
            totals = changelist.queryset.order_by().values('reason').annotate(total=Count('id')).order_by('-total')
            response.context_data['robbo_totals'] = [
                {'label': labels.get(row['reason'], row['reason']), 'total': row['total']} for row in totals
            ]
        return response
