# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution (curator chat). See NOTICE at repository root.
"""
The «Вопрос куратору» course tab (a dynamic tab, no Studio setting): only for ordinary learners. The course
team and platform staff answer in the instructor dashboard and have no such tab.
"""

from django.utils.translation import get_language
from xmodule.tabs import CourseTab

from .texts import TEXTS


class CuratorChatTab(CourseTab):
    """Links to the learner's conversation with the curators (views.learner_page)."""

    type = 'robbo_curator_chat'
    title = TEXTS['en']['tab']
    priority = 90
    view_name = 'robbo_curator_chat:learner'
    is_dynamic = True
    is_hideable = False

    def __init__(self, tab_dict):
        super().__init__(tab_dict)
        language = (get_language() or 'ru').split('-')[0]
        # The course home API translates ``title`` with the platform catalog: give it the final text.
        self.title = self.name = TEXTS.get(language, TEXTS['en'])['tab']

    @classmethod
    def is_enabled(cls, course, user=None):
        from lms.djangoapps.courseware.masquerade import get_masquerade_role  # pylint: disable=import-outside-toplevel
        from .access import can_ask, is_team_or_staff  # pylint: disable=import-outside-toplevel
        if not can_ask(user, course.id):
            return False
        # «Просмотр как учащийся»: the team sees the tab as a learner has it.
        return get_masquerade_role(user, course.id) == 'student' or not is_team_or_staff(user, course.id)
