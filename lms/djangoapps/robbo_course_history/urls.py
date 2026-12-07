# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (course history). See NOTICE at repository root.
"""URLs of the course history page (LMS)."""

from django.conf import settings
from django.urls import path, re_path

from . import views

app_name = 'robbo_course_history'

urlpatterns = [
    path('robbo/course-history/', views.history, name='all'),
    re_path(fr'^robbo/course-history/{settings.COURSE_ID_PATTERN}/$', views.history, name='course'),
]
