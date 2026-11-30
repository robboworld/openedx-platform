# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""
Enrolling oneself in a course needs a confirmed email (in Open edX: an activated account).

Open edX keeps accounts that are not activated working, so the rule is checked where learners enroll
themselves: ``change_enrollment``, the enrollment and basket APIs and the choice of a course mode.
Enrolling by somebody else (course team, invite links, server-to-server calls) does not depend on it,
and courses a learner is already enrolled in stay open.
"""

from django.utils.translation import gettext as _
from edx_toggles.toggles import WaffleSwitch

# .. toggle_name: robbo_enrollment.allow_unconfirmed_email
# .. toggle_implementation: WaffleSwitch
# .. toggle_default: False
# .. toggle_description: Lets learners enroll without a confirmed email. For outages of the mail: nobody
#   can confirm an email then, so nobody new could start a course.
# .. toggle_use_cases: circuit_breaker
# .. toggle_creation_date: 2026-11-25
ALLOW_UNCONFIRMED_EMAIL = WaffleSwitch('robbo_enrollment.allow_unconfirmed_email', __name__)


def activation_required(user):
    """Whether the user has to confirm the email before enrolling in a course."""
    return bool(
        user is not None
        and user.is_authenticated
        and not user.is_active
        and not ALLOW_UNCONFIRMED_EMAIL.is_enabled()
    )


def activation_required_message():
    """Why the enrollment did not happen, for the learner."""
    return _('Confirm your email first: the link is in the message we sent when you registered.')
