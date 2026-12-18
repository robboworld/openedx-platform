# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""
One-line descriptions of the components in «Add component» → «Advanced» in Studio.

The dialog lists block names only, and «Staff Graded Points» or «Conditional» say little to an author.
``get_component_templates`` (views/component.py) adds ``description`` to the advanced templates; the
authoring MFE shows it under the name. Russian texts are in the theme ``django.po``. A block that is
not listed here goes without a description.
"""

from django.utils.translation import gettext, gettext_noop

ROBBO_COMPONENT_DESCRIPTIONS = {
    # Robbo blocks
    'stl_viewer': gettext_noop(
        'The learner opens their own 3D model (STL) and looks at it on the print bed: size, volume, '
        'whether it fits the printer.'
    ),
    'robbo_paint': gettext_noop('The learner draws right on the page; the drawing is saved.'),
    'cresp': gettext_noop('The learner places cards into the cells of a table; the right cell lights up at once.'),
    'scorm': gettext_noop('An interactive lesson made in another program and exported as a SCORM package.'),
    'kinescope': gettext_noop('A video from Kinescope.'),
    # Open edX and community blocks
    'poll': gettext_noop('One question with answer options; learners see how the others answered.'),
    'survey': gettext_noop('Several questions with the same answer options, as a table.'),
    'edx_sga': gettext_noop(
        'The learner uploads a file with their work; the course team checks it and gives a grade and a comment.'
    ),
    'staffgradedxblock': gettext_noop(
        'Points for work checked outside the course: the course team fills in a table of points and uploads it.'
    ),
    'done': gettext_noop('A button the learner presses to mark that they have finished with this page.'),
    'google-document': gettext_noop('Shows a Google document, spreadsheet, presentation or form on the page.'),
    'google-calendar': gettext_noop('Shows a Google calendar on the page.'),
    'lti_consumer': gettext_noop(
        'Opens a tool from another site inside the course (LTI standard) and can take the grade from it.'
    ),
    'word_cloud': gettext_noop('Learners type words, and the most frequent ones form a cloud.'),
    'split_test': gettext_noop(
        'Shows different versions of the content to different groups of learners to compare them.'
    ),
    'conditional': gettext_noop('Shows content only after the learner has done another component.'),
}


def component_description(category):
    """The description of an advanced component type in the current language, or None."""
    text = ROBBO_COMPONENT_DESCRIPTIONS.get(category)
    return gettext(text) if text else None  # pylint: disable=translation-of-non-string
