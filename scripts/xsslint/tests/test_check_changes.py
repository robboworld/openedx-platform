# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

"""Regression tests for the CI comparison against a Git tree."""
import os
import tempfile
from pathlib import Path
from unittest import TestCase

from scripts.xsslint.check_changes import check, git


class TestChangedFindings(TestCase):
    """Use a temporary Git index without committing or publishing any files."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(temp.name)
        git('init', '-q')
        self.template = Path('card.underscore')
        self.template.write_text('<%= title %>\n', encoding='utf-8')
        git('add', self.template.name)
        self.base = git('write-tree').decode().strip()

    def test_move_or_fix(self):
        self.template.write_text('\n<%= title %>\n', encoding='utf-8')
        self.assertEqual(check(self.base), 0)
        self.template.write_text('<%- title %>\n', encoding='utf-8')
        self.assertEqual(check(self.base), 0)

    def test_new_expression_at_same_count(self):
        self.template.write_text('<%= description %>\n', encoding='utf-8')
        self.assertEqual(check(self.base), 1)

    def test_extra_copy(self):
        self.template.write_text('<%= title %>\n<%= title %>\n', encoding='utf-8')
        self.assertEqual(check(self.base), 1)

    def test_new_file(self):
        other = Path('header.underscore')
        other.write_text('<%= title %>\n', encoding='utf-8')
        git('add', other.name)
        self.assertEqual(check(self.base), 1)
