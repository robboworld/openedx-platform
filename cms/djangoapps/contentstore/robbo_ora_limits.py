# Copyright (C) 2024-2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only

"""Robbo ORA: per-block file count/size limits, score on submit, retake option, and Studio template overrides."""

import json
import logging
from pathlib import Path

import yaml
from django.conf import settings
from django.utils import translation
from voluptuous import Optional, Schema
from xblock.fields import Boolean, Dict, Integer, Scope

from xmodule.course_metadata_utils import is_russian_language

from .robbo_ora_retake import insert_retake_block, patch_ora_retake

ROBBO_ORA_DEFAULT_MAX_FILES_COUNT = getattr(settings, 'ROBBO_ORA_DEFAULT_MAX_FILES_COUNT', 1)
ROBBO_ORA_MAX_FILES_COUNT_CAP = getattr(settings, 'ROBBO_ORA_MAX_FILES_COUNT_CAP', 20)
ROBBO_ORA_DEFAULT_MAX_FILE_BYTES = 5 * 1000 * 1000  # 5 MB
# "Larger files" option: per-extension limit in MB, 1..cap. Keep in sync with the LMS Caddy limit for
# /openassessment/fileupload/* (tutor-plugin-robbo-mfe-branding, caddyfile-lms patch).
ROBBO_ORA_LARGE_FILE_MB_CAP = getattr(settings, 'ROBBO_ORA_LARGE_FILE_MB_CAP', 50)
# Scorer of the automatic staff assessment ("Score on submit"); not a real user, so no username is shown.
ROBBO_ORA_AUTO_SCORER_ID = 'robbo-auto-score'
_OLX_FIELDS = (
    'max_files_count', 'robbo_large_files', 'robbo_file_size_limits', 'robbo_auto_score', 'robbo_allow_retake',
)

log = logging.getLogger(__name__)


def _robbo_ora_max_file_upload_bytes():
    return getattr(settings, 'STUDENT_FILEUPLOAD_MAX_SIZE', ROBBO_ORA_DEFAULT_MAX_FILE_BYTES)

_TEMPLATE_DIR = Path(__file__).resolve().parent / 'templates' / 'legacy' / 'edit'
_TEMPLATE_OVERRIDE = _TEMPLATE_DIR / 'oa_edit_basic_settings_list.html'
_CRITERION_TEMPLATE_OVERRIDE = _TEMPLATE_DIR / 'oa_edit_criterion.html'
_LMS_TEMPLATE_DIR = Path(__file__).resolve().parent / 'templates' / 'legacy'
_RESPONSE_TEMPLATE_DIR = _LMS_TEMPLATE_DIR / 'response'
_UPLOADED_FILE_TEMPLATE_OVERRIDE = _LMS_TEMPLATE_DIR / 'oa_uploaded_file.html'
_RESPONSE_TEMPLATE_OVERRIDE = _RESPONSE_TEMPLATE_DIR / 'oa_response.html'

_STUDIO_HINT_CSS = """
<style type="text/css">
#openassessment-editor .setting-help,
#openassessment-editor .openassessment_description,
#openassessment-editor .openassessment_tab_instructions,
#openassessment-editor .tip.setting-help {
    color: #000 !important;
}
#openassessment_validation_alert.covered {
    display: none !important;
}
#openassessment_validation_alert:not(.covered) {
    display: block !important;
}
#openassessment-editor .robbo-ora-necessity-hint {
    color: #8f2f1f !important;
    font-weight: 600;
    margin-top: 0.5em;
}
#openassessment-editor .robbo-ora-necessity-hint.is--visible {
    display: block !important;
}
#openassessment-editor .robbo-ora-necessity-hint.is--hidden {
    display: none !important;
}
#openassessment-editor .robbo-ora-large-files {
    margin-top: 16px;
}
#openassessment-editor .robbo-ora-large-files__toggle,
#openassessment-editor .robbo-ora-toggle {
    display: flex;
    align-items: center;
    gap: 10px;
}
#openassessment-editor .robbo-ora-large-files__toggle label.setting-label,
#openassessment-editor .robbo-ora-toggle label.setting-label {
    width: auto;
    margin: 0;
    cursor: pointer;
}
/* Studio stretches every settings input to 45% width; keep the checkbox at its natural size. */
#openassessment-editor .robbo-ora-large-files__toggle input.robbo-ora-large-files__checkbox,
#openassessment-editor .robbo-ora-toggle input.robbo-ora-toggle__checkbox {
    flex: 0 0 auto;
    width: 18px;
    min-width: 0;
    height: 18px;
    margin: 0;
    padding: 0;
    accent-color: #00af41;
    cursor: pointer;
}
#openassessment-editor .robbo-ora-size-limits.is--hidden,
#openassessment-editor .robbo-ora-size-limits__empty.is--hidden {
    display: none;
}
#openassessment-editor .robbo-ora-size-limits__title {
    display: block;
    width: auto;
    margin: 8px 0;
}
#openassessment-editor .robbo-ora-size-limits__list {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
    gap: 8px 24px;
    margin: 0 0 8px;
    padding: 0;
    list-style: none;
}
#openassessment-editor .robbo-ora-size-limits__row {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0;
}
#openassessment-editor .robbo-ora-size-limits__row label {
    min-width: 64px;
    color: #383838;
    font-weight: 600;
}
#openassessment-editor .robbo-ora-size-limits__row input.setting-input {
    width: 72px;
    min-width: 0;
    text-align: right;
}
#openassessment-editor .robbo-ora-size-limits__row input.is--invalid {
    border-color: #c23c2a;
}
</style>
"""

# ORA {% include %} uses django.template.loader, not studio_mixin.get_template.
_NECESSITY_LABELS_INLINE_JS = """
<script type="text/javascript">
(function () {
  var EN = { required: 'Required', optional: 'Optional', '': 'None' };
  var RU = { required: 'Обязательно', optional: 'Необязательно', '': 'Нет' };
  function syncNecessityLabels() {
    ['openassessment_submission_text_response', 'openassessment_submission_file_upload_response'].forEach(
      function (id) {
        var el = document.getElementById(id);
        if (!el) {
          return;
        }
        var lang = (el.getAttribute('data-robbo-ora-ui-lang') || '').toLowerCase();
        var labels = lang.indexOf('ru') === 0 ? RU : EN;
        Array.prototype.forEach.call(el.options, function (opt) {
          if (Object.prototype.hasOwnProperty.call(labels, opt.value) && opt.textContent !== labels[opt.value]) {
            opt.textContent = labels[opt.value];
          }
        });
      },
    );
  }
  // One pass, no MutationObserver: the label writes retriggered it endlessly and froze Studio.
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', syncNecessityLabels);
  } else {
    syncNecessityLabels();
  }
})();
</script>
"""


def _effective_max_files_count(block):
    count = getattr(block, 'max_files_count', None)
    if not count or count < 1:
        count = ROBBO_ORA_DEFAULT_MAX_FILES_COUNT
    return min(int(count), ROBBO_ORA_MAX_FILES_COUNT_CAP)


def _default_file_mb():
    return max(1, _robbo_ora_max_file_upload_bytes() // (1000 * 1000))


def _allowed_extensions(block):
    """Extensions the learner may upload (preset list for image / pdf-and-image, else the custom list)."""
    getter = getattr(block, 'get_allowed_file_types_or_preset', None)
    extensions = getter() if getter else None
    return [str(ext).strip().strip('.').lower() for ext in (extensions or []) if str(ext).strip()]


def _normalize_size_limits(raw):
    """{ext: MB} with lower-case extensions and MB clamped to 1..ROBBO_ORA_LARGE_FILE_MB_CAP."""
    limits = {}
    for ext, value in (raw or {}).items():
        ext = str(ext).strip().strip('.').lower()
        try:
            mb = int(value)
        except (TypeError, ValueError):
            continue
        if ext:
            limits[ext] = max(1, min(mb, ROBBO_ORA_LARGE_FILE_MB_CAP))
    return limits


def _file_size_limits_mb(block):
    """
    Per-extension limits shown to learners and enforced in robbo-ora-lms-patch.js.

    Empty dict when the "larger files" option is off: then the global STUDENT_FILEUPLOAD_MAX_SIZE applies.
    """
    if not getattr(block, 'robbo_large_files', False):
        return {}
    saved = _normalize_size_limits(getattr(block, 'robbo_file_size_limits', None))
    default_mb = _default_file_mb()
    return {ext: saved.get(ext, default_mb) for ext in _allowed_extensions(block)}


def _group_size_limits(size_limits):
    """[('jpg, pdf, png', 5), ...]: one row per size, largest first, extensions alphabetical within a row."""
    groups = {}
    for ext, mb in size_limits.items():
        groups.setdefault(mb, []).append(ext)
    return [(', '.join(sorted(exts)), mb) for mb, exts in sorted(groups.items(), reverse=True)]


def _learner_max_files_count(block):
    """File limit shown to the learner: 1 when multiple files are not allowed."""
    if not getattr(block, 'allow_multiple_files', True):
        return 1
    return _effective_max_files_count(block)


class _RobboOraFilesLimitMixin:
    """Mixin registered at runtime so max_files_count gets a proper field name."""

    max_files_count = Integer(
        display_name='Maximum File Uploads',
        default=ROBBO_ORA_DEFAULT_MAX_FILES_COUNT,
        scope=Scope.settings,
    )
    robbo_large_files = Boolean(
        display_name='Larger file sizes',
        default=False,
        scope=Scope.settings,
    )
    robbo_file_size_limits = Dict(
        display_name='Maximum file size per extension, MB',
        default={},
        scope=Scope.settings,
    )
    robbo_auto_score = Boolean(
        display_name='Score on submit',
        default=False,
        scope=Scope.settings,
    )
    robbo_allow_retake = Boolean(
        display_name='Retake after grading',
        default=False,
        scope=Scope.settings,
    )
    robbo_retake_granted = Boolean(
        help='The current attempt is a retake the grader allowed: the deadline does not apply to it.',
        default=False,
        scope=Scope.user_state,
    )


def _register_max_files_count_field(open_assessment_block):
    """
    Register max_files_count via mixin.

    Assigning Integer() into fields{} at runtime leaves field.name='unknown' and
    breaks LMS staff preview (KeyError in add_staff_markup).
    """
    for field_name in (
        'max_files_count', 'robbo_large_files', 'robbo_file_size_limits', 'robbo_auto_score',
        'robbo_allow_retake', 'robbo_retake_granted',
    ):
        existing = open_assessment_block.fields.get(field_name)
        if existing is not None and getattr(existing, 'name', None) == 'unknown':
            del open_assessment_block.fields[field_name]

    if _RobboOraFilesLimitMixin not in open_assessment_block.__bases__:
        open_assessment_block.__bases__ = (
            _RobboOraFilesLimitMixin,
        ) + open_assessment_block.__bases__


def patch_ora_runtime_limits():
    """Runtime file-upload cap (CMS + LMS)."""
    from openassessment.xblock.openassessmentblock import OpenAssessmentBlock

    _register_max_files_count_field(OpenAssessmentBlock)

    if getattr(OpenAssessmentBlock, '_robbo_runtime_limits_patched', False):
        return

    OpenAssessmentBlock.MAX_FILES_COUNT = property(
        _effective_max_files_count,
    )
    _patch_ora_auto_score(OpenAssessmentBlock)
    patch_ora_retake(OpenAssessmentBlock)
    _patch_ora_olx(OpenAssessmentBlock)
    _patch_ora_staff_list_unknown_scorer()
    _patch_ora_submission_files_in_storage()
    _patch_ora_submit_required_parts()
    OpenAssessmentBlock._robbo_runtime_limits_patched = True  # pylint: disable=protected-access


def _patch_ora_olx(open_assessment_block):
    """
    Keep our settings in OLX. ORA writes and reads only its own fields there, so without this they
    are lost on course export and import and on copy and paste (a rerun copies fields directly).
    """
    original_parse_xml = open_assessment_block.parse_xml.__func__
    original_add_xml_to_node = open_assessment_block.add_xml_to_node

    def add_xml_to_node(self, node):
        original_add_xml_to_node(self, node)
        for name in _OLX_FIELDS:
            field = self.fields[name]
            if field.is_set_on(self):
                node.set(name, field.to_string(getattr(self, name)))

    def parse_xml(cls, node, runtime, keys):
        block = original_parse_xml(cls, node, runtime, keys)
        for name in _OLX_FIELDS:
            serialized = node.get(name)
            if serialized is None:
                continue
            try:
                setattr(block, name, block.fields[name].from_string(serialized))
            except (TypeError, ValueError, yaml.YAMLError):
                # One bad setting must not stop the import of a whole course.
                log.warning('Robbo ORA: ignoring invalid %s=%r in %s', name, serialized, keys.usage_id)
        return block

    open_assessment_block.add_xml_to_node = add_xml_to_node
    open_assessment_block.parse_xml = classmethod(parse_xml)


def _max_points_options(criteria):
    """{criterion name: option name with the most points}; feedback-only criteria (no options) are skipped."""
    selected = {}
    for criterion in criteria or []:
        options = criterion.get('options') or []
        if options:
            best = max(options, key=lambda option: option.get('points', 0))
            selected[criterion['name']] = best['name']
    return selected


def _auto_score_submission(block, submission_uuid):
    """
    "Score on submit": full marks right after the learner submits.

    Same path as a staff grade override in ORA: a staff assessment with the top option of every
    criterion, then the workflow moves to "done" (remaining steps are skipped) and the score goes
    to the submissions API, which updates Progress. Course staff can still regrade.
    """
    from openassessment.assessment.api import staff as staff_api
    from openassessment.workflow import api as workflow_api
    from openassessment.xblock.utils.data_conversion import create_rubric_dict

    criteria = block.rubric_criteria_with_labels
    options_selected = _max_points_options(criteria)
    if not options_selected:
        return
    assessment = staff_api.create_assessment(
        submission_uuid,
        ROBBO_ORA_AUTO_SCORER_ID,
        options_selected,
        {},
        '',
        create_rubric_dict(block.prompts, criteria),
    )
    block.publish_assessment_event('openassessmentblock.staff_assess', assessment, type='full-grade')
    workflow_api.update_from_assessments(submission_uuid, None, {}, override_submitter_requirements=True)


def _patch_ora_auto_score(open_assessment_block):
    """Individual submissions only: team ORA creates its workflow elsewhere (team_workflow_mixin)."""
    original_create_workflow = open_assessment_block.create_workflow

    def create_workflow(self, submission_uuid):
        original_create_workflow(self, submission_uuid)
        if not getattr(self, 'robbo_auto_score', False):
            return
        try:
            _auto_score_submission(self, submission_uuid)
        except Exception:  # pylint: disable=broad-except
            # The response is already saved; staff can still grade it by hand.
            log.exception('Robbo ORA: automatic score failed for submission %s', submission_uuid)

    open_assessment_block.create_workflow = create_workflow


def _patch_ora_staff_list_unknown_scorer():
    """
    Keep answers whose grader is not a user in the ORA staff grading list.

    The stock list (edx-ora2 StaffGraderMixin.list_staff_workflows) drops the whole row when the
    grader has no username, so every "Score on submit" answer (scorer ROBBO_ORA_AUTO_SCORER_ID) was
    missing from it. Such answers are listed with no grader; «Проверка по учащимся»
    (lms/djangoapps/robbo_ora/learner_grading.py) uses the same serializer.
    """
    from openassessment.staffgrader.serializers.submission_list import (
        MissingContextException,
        SubmissionListSerializer,
    )

    original_get_graded_by = SubmissionListSerializer.get_gradedBy

    def get_gradedBy(self, workflow):  # pylint: disable=invalid-name
        try:
            return original_get_graded_by(self, workflow)
        except MissingContextException:
            return None

    SubmissionListSerializer.get_gradedBy = get_gradedBy


def _patch_ora_submission_files_in_storage():
    """
    Only files that are in storage go into a submission.

    ORA saves the file metadata (save_files_descriptions) before the file itself is uploaded and
    builds file_keys from that metadata alone, so a failed upload left graders a file that cannot
    be opened, and a direct handler call could "attach" a file that was never uploaded.
    """
    from openassessment.xblock.apis.submissions.file_api import FileAPI

    original_get_uploads = FileAPI.get_uploads_for_submission

    def get_uploads_for_submission(self):
        uploads = original_get_uploads(self)
        stored = [upload for upload in uploads if upload.download_url]
        if len(stored) != len(uploads):
            log.warning(
                'Robbo ORA: %d of %d files are missing from storage and are left out of the submission',
                len(uploads) - len(stored), len(uploads),
            )
        return stored

    FileAPI.get_uploads_for_submission = get_uploads_for_submission


def _patch_ora_submit_required_parts():
    """
    Server-side check of a required text and a required file.

    edx-ora2 checks them only in the learner's browser (oa_response.js#isValidForSubmit), so direct
    calls of the submit handler got answers without the required part accepted, and with
    "Score on submit" they got full marks. Same rules and messages as the browser check; blank text
    is judged the same way ($.trim).
    """
    from openassessment.xblock.apis.submissions import submissions_actions
    from openassessment.xblock.apis.submissions.errors import SubmissionValidationException

    original_submit = submissions_actions.submit

    def submit(text_responses, block_config_data, block_submission_data, block_workflow_data):
        # Malformed input, Studio preview and repeat submissions keep the stock errors.
        if (
            isinstance(text_responses, list)
            and all(isinstance(part, str) for part in text_responses)
            and not block_config_data.in_studio_preview
            and not block_submission_data.has_submitted
        ):
            translate = block_config_data.translate
            if block_config_data.text_response == 'required' and not any(part.strip() for part in text_responses):
                raise SubmissionValidationException(translate('Please provide a response.'))
            if (
                block_config_data.file_upload_type
                and block_config_data.file_upload_response == 'required'
                and not block_submission_data.files.get_uploads_for_submission()
            ):
                raise SubmissionValidationException(translate('Please upload a file.'))
        return original_submit(text_responses, block_config_data, block_submission_data, block_workflow_data)

    submissions_actions.submit = submit


def patch_ora_studio_editor():  # pylint: disable=too-many-statements
    """Studio editor schema, template override, and save handler (CMS only)."""
    from openassessment.xblock import studio_mixin as studio_mixin_module
    from openassessment.xblock.openassessmentblock import OpenAssessmentBlock
    from openassessment.xblock.utils import schema as schema_module
    from django.contrib.staticfiles.storage import staticfiles_storage
    from django.template.loader import get_template as django_get_template

    if getattr(OpenAssessmentBlock, '_robbo_studio_editor_patched', False):
        return

    patch_ora_runtime_limits()
    _patch_ora_template_loader()

    schema_dict = dict(schema_module.EDITOR_UPDATE_SCHEMA.schema)
    schema_dict[Optional('max_files_count')] = int
    schema_dict[Optional('robbo_large_files')] = bool
    schema_dict[Optional('robbo_file_size_limits')] = dict
    schema_dict[Optional('robbo_auto_score')] = bool
    schema_dict[Optional('robbo_allow_retake')] = bool
    updated_schema = Schema(schema_dict)
    # studio_mixin imports EDITOR_UPDATE_SCHEMA at load time; patch both bindings.
    schema_module.EDITOR_UPDATE_SCHEMA = updated_schema
    studio_mixin_module.EDITOR_UPDATE_SCHEMA = updated_schema

    original_editor_context = OpenAssessmentBlock.editor_context

    def editor_context(self):
        from .robbo_ora_defaults import (
            ROBBO_ORA_NECESSITY_OPTIONS_EN,
            ROBBO_ORA_NECESSITY_OPTIONS_RU,
        )
        from .robbo_ora_i18n import effective_ora_ui_language, robbo_ora_catalog_message

        context = original_editor_context(self)
        context['max_files_count'] = _effective_max_files_count(self)
        max_upload_mb = _robbo_ora_max_file_upload_bytes() // (1000 * 1000)
        context['max_upload_mb'] = max_upload_mb
        ui_lang = effective_ora_ui_language()
        context['robbo_ora_ui_language'] = ui_lang
        context['robbo_ora_studio_english'] = not is_russian_language(ui_lang)
        if is_russian_language(ui_lang):
            context['necessity_options'] = dict(ROBBO_ORA_NECESSITY_OPTIONS_RU)
        else:
            context['necessity_options'] = dict(ROBBO_ORA_NECESSITY_OPTIONS_EN)
        # The Russian catalog is empty for an English UI (courses, en users), so look strings up
        # with an English fallback instead of indexing it.
        context['file_upload_max_size_help'] = robbo_ora_catalog_message(
            'By default each file may be up to %(max_mb)s MB. Turn on "Larger file sizes" to set a limit '
            'for each file type (up to %(cap_mb)s MB).',
            max_mb=max_upload_mb,
            cap_mb=ROBBO_ORA_LARGE_FILE_MB_CAP,
        )
        context['robbo_large_files'] = bool(getattr(self, 'robbo_large_files', False))
        context['robbo_auto_score'] = bool(getattr(self, 'robbo_auto_score', False))
        context['robbo_allow_retake'] = bool(getattr(self, 'robbo_allow_retake', False))
        context['robbo_default_file_mb'] = _default_file_mb()
        context['robbo_large_file_mb_cap'] = ROBBO_ORA_LARGE_FILE_MB_CAP
        context['robbo_file_size_limits_json'] = json.dumps(
            _normalize_size_limits(getattr(self, 'robbo_file_size_limits', None)),
        )
        context['robbo_preset_extensions_json'] = json.dumps({
            'image': list(self.ALLOWED_IMAGE_EXTENSIONS),
            'pdf-and-image': list(self.ALLOWED_FILE_EXTENSIONS),
        })
        context['file_upload_description_help'] = robbo_ora_catalog_message(
            'Learners may leave file descriptions empty; a dash is saved when no description is provided.'
        )
        return context

    OpenAssessmentBlock.editor_context = editor_context

    from xblock.core import XBlock

    original_update = OpenAssessmentBlock.update_editor_context
    # StudioMixin.update_editor_context is wrapped by @XBlock.json_handler; call the
    # inner implementation and re-register the handler on our wrapper (replacing the
    # method without @json_handler breaks ORA save with NoSuchHandlerError / HTTP 404).
    if getattr(original_update, '_is_xblock_handler', False):
        original_update = original_update.__wrapped__

    def _robbo_update_editor_context(self, data, suffix=''):
        payload = dict(data)
        raw_count = payload.pop('max_files_count', None)
        raw_large_files = payload.pop('robbo_large_files', None)
        raw_size_limits = payload.pop('robbo_file_size_limits', None)
        raw_auto_score = payload.pop('robbo_auto_score', None)
        raw_allow_retake = payload.pop('robbo_allow_retake', None)
        result = original_update(self, payload, suffix=suffix)
        if result.get('success'):
            if raw_count is not None:
                try:
                    count = int(raw_count)
                except (TypeError, ValueError):
                    count = ROBBO_ORA_DEFAULT_MAX_FILES_COUNT
                self.max_files_count = max(
                    1, min(count, ROBBO_ORA_MAX_FILES_COUNT_CAP),
                )
            if raw_large_files is not None:
                self.robbo_large_files = bool(raw_large_files)
            if raw_size_limits is not None:
                self.robbo_file_size_limits = _normalize_size_limits(raw_size_limits)
            if raw_auto_score is not None:
                self.robbo_auto_score = bool(raw_auto_score)
            if raw_allow_retake is not None:
                self.robbo_allow_retake = bool(raw_allow_retake)
        return result

    OpenAssessmentBlock.update_editor_context = XBlock.json_handler(_robbo_update_editor_context)

    def get_template(template_name, using=None):
        return django_get_template(template_name, using=using)

    studio_mixin_module.get_template = get_template

    original_studio_view = OpenAssessmentBlock.studio_view

    def studio_view(self, context=None):
        from .robbo_ora_i18n import effective_ora_ui_language

        ui_lang = effective_ora_ui_language()
        if is_russian_language(ui_lang):
            translation.activate('ru')
        elif ui_lang:
            translation.activate(ui_lang)
        fragment = original_studio_view(self, context)
        fragment.content = (
            _STUDIO_HINT_CSS + fragment.content + _NECESSITY_LABELS_INLINE_JS
        )
        fragment.add_javascript_url(staticfiles_storage.url('js/robbo-ora-studio-patch.js'))
        return fragment

    OpenAssessmentBlock.studio_view = studio_view
    OpenAssessmentBlock._robbo_studio_editor_patched = True  # pylint: disable=protected-access


_ORA_TEMPLATE_OVERRIDES = {
    'legacy/oa_uploaded_file.html': _UPLOADED_FILE_TEMPLATE_OVERRIDE,
    'legacy/response/oa_response.html': _RESPONSE_TEMPLATE_OVERRIDE,
}


def _robbo_ora_template_override(template_name):
    """Resolve the ROBBO override for a given ORA template."""
    override_path = _ORA_TEMPLATE_OVERRIDES.get(template_name)
    if override_path and override_path.is_file():
        from django.template import engines

        return engines['django'].from_string(override_path.read_text(encoding='utf-8'))
    return None


def _robbo_ora_settings_list_template():
    """Load the overridden settings list for the ORA editor."""
    if not _TEMPLATE_OVERRIDE.is_file():
        return None
    from django.template import engines

    return engines['django'].from_string(_TEMPLATE_OVERRIDE.read_text(encoding='utf-8'))


def _patch_ora_template_loader():
    """Override ORA templates for Studio {% include %} and LMS render_assessment."""
    import django.template.loader as template_loader
    import openassessment.xblock.openassessmentblock as oa_block_module

    if getattr(template_loader, '_robbo_ora_template_loader_patched', False):
        return

    original_get_template = template_loader.get_template

    def robbo_get_template(template_name, using=None):
        if template_name == 'legacy/edit/oa_edit_basic_settings_list.html':
            settings_tpl = _robbo_ora_settings_list_template()
            if settings_tpl is not None:
                return settings_tpl
        from .robbo_ora_i18n import effective_ora_ui_language

        ui_lang = effective_ora_ui_language()
        if is_russian_language(ui_lang):
            override = _robbo_ora_template_override(template_name)
            if override is not None:
                return override
            if template_name == 'legacy/edit/oa_edit_criterion.html' and _CRITERION_TEMPLATE_OVERRIDE.is_file():
                from django.template import engines

                return engines['django'].from_string(
                    _CRITERION_TEMPLATE_OVERRIDE.read_text(encoding='utf-8'),
                )
        return original_get_template(template_name, using=using)

    template_loader.get_template = robbo_get_template
    oa_block_module.get_template = robbo_get_template
    template_loader._robbo_ora_template_loader_patched = True  # pylint: disable=protected-access


def _wrap_ora_learner_fragment(original_view, max_bytes, max_mb, patch_js_path):
    """Inject upload limit, JS patch, and optional Russian locale into LMS/Studio ORA shell."""
    from django.contrib.staticfiles.storage import staticfiles_storage

    def wrapped_view(self, context=None):
        from .robbo_ora_i18n import ROBBO_ORA_RESPONSE_STEP_CSS

        if is_russian_language(translation.get_language()):
            translation.activate('ru')
        fragment = original_view(self, context)
        inline = (
            f'<script>window.ROBBO_ORA_MAX_FILE_BYTES={max_bytes};'
            f'window.ROBBO_ORA_MAX_FILE_MB={max_mb};</script>'
            f'<style type="text/css">{ROBBO_ORA_RESPONSE_STEP_CSS}</style>'
        )
        fragment.content = inline + fragment.content
        fragment.add_javascript_url(staticfiles_storage.url('js/robbo-ora-lms-patch.js'))
        return fragment

    return wrapped_view


def patch_ora_student_view():
    """Learner view (LMS + Studio preview): upload limit, JS patch, template overrides."""
    from openassessment.xblock.openassessmentblock import OpenAssessmentBlock
    from webob.response import Response

    if getattr(OpenAssessmentBlock, '_robbo_ora_student_view_patched', False):
        return

    patch_ora_runtime_limits()
    _patch_ora_template_loader()

    max_bytes = _robbo_ora_max_file_upload_bytes()
    max_mb = max_bytes // (1000 * 1000)

    _patch_js_path = Path(__file__).resolve().parents[3] / 'lms' / 'static' / 'js' / 'robbo-ora-lms-patch.js'

    original_student_view = OpenAssessmentBlock.student_view
    original_author_view = OpenAssessmentBlock.author_view
    original_render_assessment = OpenAssessmentBlock.render_assessment

    def render_assessment(self, path, context_dict=None):
        """Render ORA step HTML with Russian locale, upload limits and response-step styles."""
        from .robbo_ora_i18n import ROBBO_ORA_RESPONSE_STEP_CSS

        if is_russian_language(translation.get_language()):
            translation.activate('ru')
        is_response_step = bool(path and 'legacy/response/oa_response' in path)
        if is_response_step:
            context_dict = dict(context_dict or {})
            learner_max_files = _learner_max_files_count(self)
            context_dict['robbo_max_files_count'] = learner_max_files
            # Singular picker/button labels and no `multiple` when only one file fits.
            context_dict['robbo_multiple_files'] = learner_max_files > 1
            # {% include %} resolves names through the Django engine loaders, not the patched
            # get_template(), so hand the override over as a template object.
            context_dict['robbo_uploaded_file_template'] = _robbo_ora_template_override(
                'legacy/oa_uploaded_file.html',
            )
            context_dict['robbo_max_file_mb'] = max_mb
            size_limits = _file_size_limits_mb(self)
            context_dict['robbo_file_size_limits'] = _group_size_limits(size_limits)
            context_dict['robbo_file_size_limits_json'] = json.dumps(size_limits)
        response = original_render_assessment(self, path, context_dict)
        html = insert_retake_block(self, path, response.text)
        if is_response_step and ROBBO_ORA_RESPONSE_STEP_CSS:
            html = f'<style type="text/css">{ROBBO_ORA_RESPONSE_STEP_CSS}</style>{html}'
        if html != response.text:
            charset = response.charset or 'utf-8'
            return Response(
                body=html.encode(charset),
                content_type=response.content_type,
                charset=charset,
            )
        return response

    OpenAssessmentBlock.student_view = _wrap_ora_learner_fragment(
        original_student_view, max_bytes, max_mb, _patch_js_path,
    )
    OpenAssessmentBlock.author_view = _wrap_ora_learner_fragment(
        original_author_view, max_bytes, max_mb, _patch_js_path,
    )
    OpenAssessmentBlock.render_assessment = render_assessment
    OpenAssessmentBlock._robbo_ora_student_view_patched = True  # pylint: disable=protected-access


# Backward-compatible alias (LMS app imports this name).
patch_ora_lms_student_view = patch_ora_student_view
