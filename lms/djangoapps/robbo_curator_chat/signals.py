# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (curator chat). See NOTICE at repository root.
"""Account retirement removes the learner's conversations and blanks the texts the user wrote."""

from django.dispatch import receiver

from openedx.core.djangoapps.user_api.accounts.signals import USER_RETIRE_LMS_MISC

from .chat import retire_user


@receiver(USER_RETIRE_LMS_MISC)
def _on_retire(sender, **kwargs):  # pylint: disable=unused-argument
    user = kwargs.get('user')
    if user is not None:
        retire_user(user)
