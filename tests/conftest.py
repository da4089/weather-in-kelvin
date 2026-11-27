"""Shared fixtures.

No test talks to OpenWeatherMap: requests.get is always replaced by a fake,
and a dummy API key is set before app.py is imported.
"""

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote
from wsgiref.util import setup_testing_defaults

import pytest

REPO = Path(__file__).resolve().parent.parent

# app.py reads the key at import time, so set it first.  Always override,
# so a real key in the developer's environment is never used.
os.environ['OWM_API_KEY'] = 'test-key'
sys.path.insert(0, str(REPO))

import app as app_module  # noqa: E402
import requests  # noqa: E402


@dataclass
class Response:
    status: int
    headers: dict
    body: bytes

    def json(self):
        return json.loads(self.body)


def sample_weather(name='London', temp=280.3):
    """A minimal OpenWeatherMap-shaped reply."""
    return {
        'name': name,
        'weather': [{'description': 'overcast clouds'}],
        'main': {'temp': temp, 'feels_like': temp - 4.6, 'temp_min': temp - 1.2,
                 'temp_max': temp + 0.8, 'humidity': 80, 'pressure': 1019},
    }


class FakeReply:
    def __init__(self, status_code, data=None):
        self.status_code = status_code
        self._data = data

    def json(self):
        return self._data


@dataclass
class FakeOWM:
    """Stands in for requests.get.  Set `handler` to control replies."""
    calls: list = field(default_factory=list)
    handler: object = None

    def __call__(self, url, params=None, timeout=None):
        self.calls.append({'url': url, 'params': params, 'timeout': timeout})
        if self.handler is not None:
            return self.handler(params['q'])
        return FakeReply(200, sample_weather(name=params['q']))

    @property
    def places(self):
        return [c['params']['q'] for c in self.calls]


class Clock:
    """Controllable replacement for time.monotonic()."""
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture
def app():
    return app_module


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    """Every test: fresh cache and limiter, static files found, no network."""
    monkeypatch.chdir(REPO)
    app_module._cache.clear()
    app_module._upstream_calls.clear()
    monkeypatch.setattr(app_module.requests, 'get', _no_network)
    yield
    app_module._cache.clear()
    app_module._upstream_calls.clear()


def _no_network(*args, **kwargs):
    raise AssertionError('test tried to reach the network; use the owm fixture')


@pytest.fixture
def owm(monkeypatch):
    fake = FakeOWM()
    monkeypatch.setattr(app_module.requests, 'get', fake)
    return fake


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(app_module.time, 'monotonic', c)
    return c


@pytest.fixture
def get():
    """Call the WSGI app directly.  `path` is the raw (encoded) URL path,
    decoded the way gunicorn does before it reaches the app."""
    def _get(path):
        environ = {}
        setup_testing_defaults(environ)
        environ['PATH_INFO'] = unquote(path, encoding='latin-1')
        captured = {}

        def start_response(status, headers, exc_info=None):
            captured['status'] = int(status.split()[0])
            captured['headers'] = dict(headers)

        body = b''.join(app_module.application(environ, start_response))
        return Response(captured['status'], captured['headers'], body)
    return _get


__all__ = ['FakeReply', 'sample_weather', 'requests']
