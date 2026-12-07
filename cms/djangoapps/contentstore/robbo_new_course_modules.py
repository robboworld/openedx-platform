# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
#
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""
Extra components in the «New course» form of Studio home (frontend-app-authoring).

The author ticks the components the course needs (Kinescope, SCORM, STL viewer…) while creating it,
instead of creating an empty course and typing block names into «Advanced Module List» of Advanced
Settings. The form gets the offer from the Studio home API (``robbo_new_course_modules``) and posts the
ticked types as ``advanced_modules`` together with the new course (``views/course.py``). Reruns copy the
list of the source course; a course created from an archive gets the list of the archive.

Offered: block types of the ``ROBBO_NEW_COURSE_MODULES`` setting (``DEFAULT_NEW_COURSE_MODULES``
otherwise), in that order, that are installed and not disabled here. Blocks Studio shows in every course
(``DEFAULT_ADVANCED_MODULES``: poll, survey, LTI, Google documents…) need no ticking. Users who may not
open Advanced Settings (``DISABLE_ADVANCED_SETTINGS``) get no offer, and their list is not taken.
"""

from django.conf import settings

from common.djangoapps.student.auth import has_studio_advanced_settings_access

DEFAULT_NEW_COURSE_MODULES = ('kinescope', 'scorm', 'stl_viewer', 'robbo_paint', 'cresp')


def _offered_types(user):
    """Block types the form offers to this user, in the order of the setting."""
    if not has_studio_advanced_settings_access(user):
        return []
    # pylint: disable-next=import-outside-toplevel
    from cms.djangoapps.contentstore.views.component import _advanced_component_types
    available = _advanced_component_types(show_unsupported=False)
    wanted = getattr(settings, 'ROBBO_NEW_COURSE_MODULES', DEFAULT_NEW_COURSE_MODULES)
    return [block_type for block_type in dict.fromkeys(wanted) if block_type in available]


def new_course_modules(user):
    """
    The offer for the «New course» form: ``[{'type': 'scorm', 'display_name': 'SCORM-пакет'}, …]``.

    The name is the one Studio shows in the «Advanced» menu of a unit.
    """
    from cms.djangoapps.contentstore.helpers import xblock_type_display_name  # pylint: disable=import-outside-toplevel
    return [
        {'type': block_type, 'display_name': str(xblock_type_display_name(block_type, block_type))}
        for block_type in _offered_types(user)
    ]


def clean_new_course_modules(user, value):
    """
    Block types to store in «Advanced Module List» of a new course from the posted ``advanced_modules``.

    Keeps only the types offered to this user, in the offer order; anything else (unknown types, not a
    list) is dropped without failing the course creation.
    """
    if not isinstance(value, list):
        return []
    ticked = {item for item in value if isinstance(item, str)}
    return [block_type for block_type in _offered_types(user) if block_type in ticked]
