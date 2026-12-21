# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Select a conservative unit matrix. Never infer scope from a truncated diff."""
import json
import os
import re
from pathlib import Path
from urllib.request import Request, urlopen


def scope(paths):
    if paths and all(re.fullmatch(r'(docs/.*[.](md|rst)|README[.]rst|CHANGELOG[.]md)', p) for p in paths):
        return 'docs'
    if paths and all(re.fullmatch(r'lms/djangoapps/robbo_\w+/.*[.]py', p) for p in paths):
        return 'robbo'
    if paths and all(re.fullmatch(r'(common/static|lms/static|cms/static)/.*[.](js|scss|css)', p) for p in paths):
        return 'assets'
    return 'full'


def choose():
    if os.environ['GITHUB_EVENT_NAME'] != 'push' or os.environ['GITHUB_REF_NAME'] not in (
        'robbo/online', 'robbo/courses'
    ):
        return 'full'
    before = os.environ['BEFORE']
    if not re.fullmatch('[a-f0-9]{40}', before) or not int(before, 16):
        return 'full'
    url = f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/compare/{before}...{os.environ['GITHUB_SHA']}"
    try:
        with urlopen(Request(url, headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN']}), timeout=15) as result:
            diff = json.load(result)
        files = diff['files']
        if diff['status'] == 'ahead' and len(files) < 300 and all(f['status'] in ('added', 'modified') for f in files):
            paths = [f['filename'] for f in files]
            selected = scope(paths)
            if selected == 'robbo':
                shards = json.loads(Path('.github/workflows/unit-test-shards.json').read_text(encoding='utf-8'))
                if not all(p.startswith(tuple(shards['lms-robbo']['paths'])) for p in paths):
                    return 'full'
            if selected == 'full' and all(p.startswith('lms/djangoapps/') for p in paths):
                pulls = url.split('/compare/')[0] + '/commits/' + os.environ['GITHUB_SHA'] + '/pulls'
                with urlopen(Request(pulls, headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN']}),
                             timeout=10) as result:
                    if any(pr['state'] == 'open' and pr['head']['sha'] == os.environ['GITHUB_SHA']
                           and pr['base']['repo']['full_name'] == os.environ['GITHUB_REPOSITORY']
                           for pr in json.load(result)):
                        return 'pr-covered'
            return selected
    except (OSError, ValueError, KeyError):
        print('Cannot establish scope, running all tests.')
    return 'full'


if __name__ == '__main__':
    selected = choose()
    shards = json.loads(Path('.github/workflows/unit-test-shards.json').read_text(encoding="utf-8"))
    versions = {'python-version': '3.11', 'django-version': 'pinned', 'mongo-version': '7.0'}
    matrix = {key: [value] for key, value in versions.items()}
    matrix['os-version'] = ['ubuntu-24.04']
    matrix['shard_name'] = list(shards)
    matrix['include'] = [
        {**versions, 'shard_name': f'xmodule-with-{app}', 'os-version': 'ubuntu-22.04'}
        for app in ('cms', 'lms')
    ]
    if selected != 'full':
        matrix.pop('include')
        matrix['shard_name'] = ['lms-robbo']
    print('Unit scope:', selected)
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
        print('matrix=' + json.dumps(matrix), file=output)
        print('scope=' + selected, file=output)
