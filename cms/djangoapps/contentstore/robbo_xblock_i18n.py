# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""
Russian for the blocks from «Advanced» in Studio whose packages carry no Russian: Poll and Survey
(xblock-poll), Staff Graded Points (staff-graded-xblock). Their strings themselves are in the theme
catalogs (``themes/conf/locale/ru``); this module covers what a catalog alone does not reach.

Poll and Survey: JS strings from the theme catalog.

The blocks translate their Python and template strings through the XBlock i18n service, so the theme
``django.po`` covers them. Their JS strings come only from the package's own bundle
``public/js/translations/<locale>/textjs.js``, read into the page as an inline script that builds a
private catalog (``window.PollXBlockI18N``, not the page-wide ``django.catalog``). The Russian bundle
has date formats only, no strings, so «Results», «Feedback» and the Studio editor labels stayed in English.

After the package's bundle a script fills ``PollXBlockI18N``'s catalog from the theme ``djangojs.po``
entries with the context ``poll xblock`` (a context, so that short words like «Answer» do not change
elsewhere), with the language's plural rule. Languages without such entries get the bundle as it is.

The sample content of a new block (Poll: «What is your favorite color?», Red / Blue / Green / Other;
Survey: the «Poll» heading, Yes / No / Maybe and three questions) is field defaults that the package
only marks for translation. Until the author changes them they are translated when read, in the
viewer's language; what the author saves in the editor is stored as it is. The same for the name
and the instructions of a new Staff Graded Points block: the package translates them once, at import,
in the server's default language.
"""

import copy
import functools
import json
import logging

from django.utils.translation import get_language, gettext, to_locale
from django.utils.translation.trans_real import DjangoTranslation

log = logging.getLogger(__name__)

ROBBO_POLL_JS_CONTEXT = 'poll xblock'


@functools.lru_cache(maxsize=8)
def robbo_poll_catalog_script(language):
    """Script that adds the theme's ``poll xblock`` strings for ``language`` to PollXBlockI18N, or ''."""
    from django.views.i18n import JavaScriptCatalog  # pylint: disable=import-outside-toplevel

    view = JavaScriptCatalog()
    view.translation = DjangoTranslation(language, domain='djangojs')
    prefix = ROBBO_POLL_JS_CONTEXT + '\x04'
    strings = {key[len(prefix):]: value for key, value in view.get_catalog().items() if key.startswith(prefix)}
    if not strings:
        return ''
    plural = view.get_plural() or '(n != 1)'
    catalog = json.dumps(strings, ensure_ascii=False).replace('<', '\\u003c')
    return (
        '\n(function (i18n) {\n'
        '  if (!i18n || !i18n.django) { return; }\n'
        '  var d = i18n.django;\n'
        f'  d.pluralidx = function (n) {{ var v = {plural}; return (typeof v === "boolean") ? (v ? 1 : 0) : v; }};\n'
        f'  var c = {catalog};\n'
        '  for (var k in c) { if (Object.prototype.hasOwnProperty.call(c, k)) { d.catalog[k] = c[k]; } }\n'
        '}(window.PollXBlockI18N));\n'
    )


def _label(item):
    """(key, {'label': text, ...}) with the label translated."""
    key, data = item
    return (key, dict(data, label=gettext(data['label'])) if data.get('label') else data)  # pylint: disable=translation-of-non-string


def _text(item):
    """(key, text) with the text translated."""
    key, text = item
    return (key, gettext(text) if text else text)  # pylint: disable=translation-of-non-string


def _translate_default(field, translate):
    """Make ``field`` give its default translated into the current language when it is read."""
    base = type(field)
    if getattr(base, '_robbo_translated_default', False):
        return
    field.__class__ = type(
        f'RobboTranslated{base.__name__}',
        (base,),
        {
            '_robbo_translated_default': True,
            'default': property(lambda self: translate(copy.deepcopy(self._default))),  # pylint: disable=protected-access
        },
    )


def _patch_sample_content(poll_block, survey_block):
    """Translated sample content of new Poll and Survey blocks."""
    # pylint: disable-next=translation-of-non-string
    text = lambda value: gettext(value) if value else value  # noqa: E731
    items = lambda value, one: [one(item) for item in value]  # noqa: E731
    for name in ('display_name', 'question'):
        _translate_default(poll_block.fields[name], text)
    _translate_default(poll_block.fields['answers'], lambda value: items(value, _label))
    for name in ('display_name', 'block_name'):
        _translate_default(survey_block.fields[name], text)
    _translate_default(survey_block.fields['answers'], lambda value: items(value, _text))
    _translate_default(survey_block.fields['questions'], lambda value: items(value, _label))


def patch_xblock_i18n():
    """Install the patches of this module; blocks that are not installed are skipped."""
    _patch_poll()
    _patch_staff_graded()


def _patch_staff_graded():
    """Staff Graded Points: name and instructions of a new block in the viewer's language."""
    try:
        from staff_graded.staff_graded import StaffGradedXBlock  # pylint: disable=import-outside-toplevel
    except ImportError:
        return
    # pylint: disable-next=translation-of-non-string
    text = lambda value: gettext(value) if value else value  # noqa: E731
    for name in ('display_name', 'instructions'):
        _translate_default(StaffGradedXBlock.fields[name], text)


def _patch_poll():
    """Poll and Survey: JS strings from the theme catalog, translated sample content."""
    try:
        from poll.poll import PollBase, PollBlock, SurveyBlock  # pylint: disable=import-outside-toplevel
    except ImportError:
        return
    if getattr(PollBase, '_robbo_js_catalog_patched', False):
        return

    original = PollBase.get_translation_content

    def get_translation_content(self):
        content = original(self)
        if to_locale(get_language() or 'en').startswith('en'):
            return content
        try:
            return content + robbo_poll_catalog_script(get_language())
        except Exception:  # pylint: disable=broad-except
            log.exception('Robbo: no theme JS strings for the Poll block')
            return content

    PollBase.get_translation_content = get_translation_content
    PollBase._robbo_js_catalog_patched = True  # pylint: disable=protected-access
    _patch_sample_content(PollBlock, SurveyBlock)
