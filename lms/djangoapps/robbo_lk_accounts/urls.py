# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

from django.urls import path

from . import service_api

app_name = 'robbo_lk_accounts'

urlpatterns = [
    # The LK server (service_api.py): kid accounts of LK classes.
    path('api/robbo/v1/lk/accounts/service/kids/', service_api.KidsView.as_view(), name='service_kids'),
]
