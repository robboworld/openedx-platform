# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Version 1 routes."""

from django.urls import path

from . import views

app_name = 'robbo_hiring'

urlpatterns = [
    path('courses/', views.Courses.as_view(), name='courses'),
    path('courses/<str:course_id>/groups/', views.Groups.as_view(), name='groups'),
    path('courses/<str:course_id>/members/', views.Members.as_view(), name='members'),
    path('invitations/', views.Invitations.as_view(), name='invitations'),
    path('changes/', views.Changes.as_view(), name='changes'),
    path('openapi.json', views.schema, name='schema'),
    path('docs/', views.swagger, name='swagger'),
]
