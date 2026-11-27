"""End-to-end test of deploy.sh against a fake server in a temp folder.

The fake `ssh` behaves like OpenSSH: it joins its arguments with spaces and
runs the result with a shell, which splits them again.  That re-splitting
is what broke APP_FILES once, so the test must keep it.  The fake `scp`
copies into the temp folder.  systemd, nginx and curl are stand-ins.
"""

import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

from conftest import REPO

REMOTE_PATHS = [
    '/var/www/weatherinkelvin-com',
    '/etc/systemd/system/weatherinkelvin.service',
    '/etc/nginx/sites-available/weatherinkelvin-com.nginx',
    '/root/deploy-weatherinkelvin',
]

FAKES = {
    # OpenSSH semantics: arguments joined into one line, run by a shell.
    'ssh': 'shift\nexec bash -c "$*"\n',
    'scp': ('args=()\nfor a in "$@"; do [ "$a" = -p ] || args+=("$a"); done\n'
            'dest=${args[-1]#*:}\nunset "args[-1]"\ncp -p "${args[@]}" "$dest"\n'),
    'systemd-analyze': 'echo "systemd-analyze $*" >> "$FAKE_LOG"\n',
    'systemctl': 'echo "systemctl $*" >> "$FAKE_LOG"\n',
    'nginx': 'echo "nginx $*" >> "$FAKE_LOG"\n',
    'journalctl': 'echo "journalctl $*" >> "$FAKE_LOG"\n',
    'curl': 'printf 200\n',
    'sleep': ':\n',
}


def app_files(script: str):
    return re.search(r'^APP_FILES="([^"]*)"', script, re.M).group(1).split()


def write_exe(path: Path, body: str):
    path.write_text('#!/bin/bash\n' + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def run_deploy(tmp_path: Path, script: str):
    root = tmp_path / 'server'
    for remote in REMOTE_PATHS:
        script = script.replace(remote, f'{root}{remote}')

    site = root / REMOTE_PATHS[0].lstrip('/')
    (site / 'venv' / 'bin').mkdir(parents=True)
    write_exe(site / 'venv' / 'bin' / 'pip', 'echo "pip $*" >> "$FAKE_LOG"\n')
    for f in app_files(script):                      # what's live before the deploy
        (site / f).write_text('old\n')
    for remote in REMOTE_PATHS[1:3]:
        target = root / remote.lstrip('/')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('old\n')

    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for name, body in FAKES.items():
        write_exe(bin_dir / name, body)

    deploy = tmp_path / 'deploy.sh'
    deploy.write_text(script)
    log = tmp_path / 'log'
    env = dict(os.environ, PATH=f'{bin_dir}:{os.environ["PATH"]}', FAKE_LOG=str(log))
    result = subprocess.run(['bash', str(deploy)], cwd=REPO, env=env,
                            capture_output=True, text=True, timeout=60)
    return result, root, site


def test_fake_ssh_resplits_arguments(tmp_path):
    """Guard the guard: the fake must split a spaced argument like real ssh."""
    write_exe(tmp_path / 'ssh', FAKES['ssh'])
    # Real ssh runs "set -- a b c ; echo $#" on the server, printing 3.
    out = subprocess.run([str(tmp_path / 'ssh'), 'host', 'set --', 'a b c', '; echo $#'],
                         capture_output=True, text=True).stdout
    assert out.strip() == '3'


def test_deploy_installs_every_file(tmp_path):
    script = (REPO / 'deploy.sh').read_text()
    result, root, site = run_deploy(tmp_path, script)
    assert result.returncode == 0, result.stdout + result.stderr

    for f in app_files(script):
        assert (site / f).read_bytes() == (REPO / f).read_bytes(), f'{f} not deployed'
    unit = root / REMOTE_PATHS[1].lstrip('/')
    nginx = root / REMOTE_PATHS[2].lstrip('/')
    assert unit.read_bytes() == (REPO / 'etc' / 'weatherinkelvin.service').read_bytes()
    assert nginx.read_bytes() == (REPO / 'etc' / 'weatherinkelvin-com.nginx').read_bytes()


def test_deploy_steps_in_order(tmp_path):
    result, _, _ = run_deploy(tmp_path, (REPO / 'deploy.sh').read_text())
    assert result.returncode == 0, result.stdout + result.stderr
    steps = [line.split()[0] + ' ' + line.split()[1]
             for line in (tmp_path / 'log').read_text().splitlines()]
    assert steps == [
        'systemd-analyze verify',
        'pip install',
        'systemctl daemon-reload',
        'systemctl restart',
        'systemctl is-active',
        'nginx -t',
        'systemctl reload',
    ]


def test_old_quoting_bug_would_be_caught(tmp_path):
    """Re-create the original bug (APP_FILES passed as one quoted argument
    and read as $5) and check this setup notices: only app.py arrived."""
    script = (REPO / 'deploy.sh').read_text()
    buggy = script
    for old, new in [
        ('"$NGINX_CONF" $APP_FILES <<\'EOF\'', '"$NGINX_CONF" "$APP_FILES" <<\'EOF\''),
        ('sitehome=$1 stage=$2 unit=$3 nginx_conf=$4\nshift 4\n',
         'sitehome=$1 stage=$2 unit=$3 nginx_conf=$4 app_files=$5\nset --\n'),
        ('for f in "$@"; do', 'for f in $app_files; do'),
        ('if [ $# -eq 0 ]; then', 'if false; then'),
    ]:
        assert old in buggy, old
        buggy = buggy.replace(old, new)
    run_deploy(tmp_path, buggy)
    site = tmp_path / 'server' / REMOTE_PATHS[0].lstrip('/')
    deployed = [f for f in app_files(script) if (site / f).read_bytes() == (REPO / f).read_bytes()]
    assert deployed == ['app.py']
