# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (curator chat). See NOTICE at repository root.
"""URLs of the curator chat (LMS)."""

from django.conf import settings
from django.urls import re_path

from . import views

app_name = 'robbo_curator_chat'

urlpatterns = [
    re_path(fr'^robbo/curator/{settings.COURSE_ID_PATTERN}/$', views.learner_page, name='learner'),
    re_path(fr'^robbo/curator/{settings.COURSE_ID_PATTERN}/thread/(?P<thread_id>\d+)/$', views.thread_page, name='thread'),
    re_path(fr'^robbo/curator/{settings.COURSE_ID_PATTERN}/curators/$', views.save_curators, name='curators'),
    re_path(fr'^robbo/curator/{settings.COURSE_ID_PATTERN}/switch/$', views.switch, name='switch'),
]
