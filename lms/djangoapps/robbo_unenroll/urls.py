# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (unenroll survey). See NOTICE at repository root.

"""URLs of the unenroll survey."""

from django.urls import path

from . import api

app_name = 'robbo_unenroll'

urlpatterns = [
    path('api/robbo/v1/unenroll-survey', api.save_answer, name='save_answer'),
]
