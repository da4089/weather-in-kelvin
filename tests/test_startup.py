import os
import subprocess
import sys

from conftest import REPO


def test_refuses_to_start_without_api_key():
    env = {k: v for k, v in os.environ.items() if k != 'OWM_API_KEY'}
    result = subprocess.run([sys.executable, '-c', 'import app'],
                            cwd=REPO, env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert "KeyError: 'OWM_API_KEY'" in result.stderr


def test_no_api_key_in_source():
    assert 'API_KEY = os.environ' in (REPO / 'app.py').read_text()
