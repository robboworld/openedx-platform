# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Install Ubuntu test packages without contacting unrelated runner repositories."""
from pathlib import Path
import subprocess
import sys

sources = next(p for p in (Path('/etc/apt/sources.list.d/ubuntu.sources'), Path('/etc/apt/sources.list'))
               if p.is_file() and p.stat().st_size)
command = [sys.executable, '.github/actions/npm-ci/retry.py', 'sudo', 'apt-get',
           '-o', 'Acquire::Retries=0', '-o', 'Acquire::http::Timeout=20',
           '-o', 'APT::Update::Error-Mode=any', '-o', f'Dir::Etc::sourcelist={sources}',
           '-o', 'Dir::Etc::sourceparts=-']
subprocess.run([*command, 'update'], check=True)
subprocess.run([*command, 'install', '-y', 'libmysqlclient-dev', 'pkg-config', 'libxmlsec1-dev',
                *sys.argv[1:]], check=True)
