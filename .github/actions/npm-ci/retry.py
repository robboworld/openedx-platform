# Copyright (C) 2026 Robbo <https://robbo.ru>
# SPDX-License-Identifier: AGPL-3.0-only
# Part of the Robbo Open edX distribution. See NOTICE at repository root.
"""Retry downloads only. Never wrap tests, builds, linters or deployment commands."""
import email.utils
import os
import re
import subprocess
import sys
import time

# Only dependency installation commands are eligible, even if a test says "503".
APT_FETCH = ('sudo', 'timeout', '-k', '10s', '150s', 'apt-get')
ALLOWED = (
    APT_FETCH,
    ('npm', 'ci'), ('npm', 'clean-install'), ('npm', 'i', '-g'),
    ('pip', 'install'), ('python', '-m', 'pip', 'install'), ('pip-sync',),
    ('docker', 'pull'), ('sudo', 'apt-get'), ('wget',), ('curl',),
    ('make', 'base-requirements'), ('make', 'test-requirements'),
    ('make', 'dev-requirements'), ('make', 'pre-requirements'), ('make', 'ubuntu-requirements'),
    ('node_modules/.bin/playwright', 'install'),
)
PERMANENT = re.compile(
    r'\b(?:401|403|404|EINTEGRITY|E401|E403|E404|ERESOLVE|unauthorized|forbidden)\b|'
    r'authentication required|certificate verify failed|hash sum mismatch|'
    r'do not match the hashes|checksum (?:failed|mismatch)|invalid signature|not signed', re.I)
TRANSIENT = re.compile(
    r'\b(?:EAI_AGAIN|ECONNRESET|ETIMEDOUT|ESOCKETTIMEDOUT|ReadTimeout|ConnectTimeout)\b|'
    r'connection reset|timed out|TLS handshake timeout|temporary failure (?:in|resolving)|'
    r'(?:HTTP(?:/[\d.]+)?|status(?: code)?|server returned|error|response|E|^|\s)[ :=]*(?:429|500|502|503|504)\b'
    r'(?=\s+(?:too many|bad gateway|service unavailable|gateway|internal server|server error)|\s*$)|'
    r'\b(?:E|HTTP(?:/[\d.]+)?[ :]+|status(?: code)?[ :=]+)(?:429|500|502|503|504)\b|'
    r'too many 5(?:00|02|03|04) error responses|curl: \(28\)', re.I | re.M)


def decision(args, output, attempt):
    if not any(tuple(args[:len(prefix)]) == prefix for prefix in ALLOWED):
        return None
    if PERMANENT.search(output) or not TRANSIENT.search(output):
        return None
    delay = 2 ** attempt
    for value in re.findall(r'(?im)retry-after:\s*([^\r\n]+)', output):
        try:
            requested = int(value) if value.strip().isdigit() else (
                email.utils.parsedate_to_datetime(value.strip()).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            continue
        delay = max(delay, requested)
    # Never retry sooner than instructed by the server.
    return delay if delay <= 120 else None


def run(args):
    env = dict(os.environ, npm_config_fetch_retries='0', PIP_RETRIES='0')
    for attempt in range(1, 4):
        result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors='replace', env=env, check=False)
        if not result.returncode:
            print(result.stdout)
            return 0
        if result.returncode == 124 and tuple(args[:len(APT_FETCH)]) == APT_FETCH:
            result.stdout += '\nAPT download timed out after 150 seconds'
        delay = decision(args, result.stdout, attempt)
        if delay is None or attempt == 3:
            print(result.stdout)
            print(f'Failed after {attempt} attempt(s), exit {result.returncode}')
            return result.returncode
        reason = TRANSIENT.search(result.stdout).group().strip()
        print(f'::warning::Transient download failure ({reason}), attempt {attempt}/3, retry in {delay:.1f}s',
              flush=True)
        time.sleep(delay)


if __name__ == '__main__':
    sys.exit(run(sys.argv[1:]))
