# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Install Ubuntu test packages without contacting unrelated runner repositories."""
from pathlib import Path
import subprocess
import sys

sources = next(p for p in (Path('/etc/apt/sources.list.d/ubuntu.sources'), Path('/etc/apt/sources.list'))
               if p.is_file() and p.stat().st_size)
apt = ['apt-get', '-o', 'Acquire::Retries=0', '-o', 'Acquire::http::Timeout=20',
       '-o', 'APT::Update::Error-Mode=any', '-o', f'Dir::Etc::sourcelist={sources}',
       '-o', 'Dir::Etc::sourceparts=-']
packages = ['install', '-y', 'libmysqlclient-dev', 'pkg-config', 'libxmlsec1-dev', *sys.argv[1:]]
# Limit download time even when the mirror keeps a connection open without making progress.
# Do not interrupt dpkg or repeat package configuration.
fetch = [sys.executable, '.github/actions/npm-ci/retry.py', 'sudo', 'timeout', '-k', '10s', '150s', *apt]
subprocess.run([*fetch, 'update'], check=True)
subprocess.run([*fetch, '--download-only', *packages], check=True)
subprocess.run(['sudo', *apt, '--no-download', *packages], check=True)
