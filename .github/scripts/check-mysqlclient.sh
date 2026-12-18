#!/usr/bin/env bash
# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.

set -euo pipefail

# A cached wheel can link against a libmysqlclient version missing on this runner.
# Importing the driver does not connect to a database.
if ! python -c 'import MySQLdb'; then
    version=$(python -c 'from importlib.metadata import version; print(version("mysqlclient"))')
    echo "::warning::Rebuilding mysqlclient $version against the runner's MySQL libraries"
    python -m pip install --no-cache-dir --no-deps --force-reinstall \
        --no-binary=mysqlclient "mysqlclient==$version"
    python -c 'import MySQLdb'
fi
