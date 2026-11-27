import re

import pytest

from conftest import REPO, app_module


@pytest.mark.parametrize('path, filename', [
    ('/', 'site.html'),
    ('/site.html', 'site.html'),
    ('/site.js', 'site.js'),
    ('/site.css', 'site.css'),
    ('/favicon.svg', 'favicon.svg'),
])
def test_static_files_served(get, path, filename):
    r = get(path)
    assert r.status == 200
    assert r.body == (REPO / filename).read_bytes()


@pytest.mark.parametrize('path', [
    '/app.py',
    '/requirements.txt',
    '/requirements-dev.txt',
    '/deploy.sh',
    '/pytest.ini',
    '/API_KEY',
    '/favicon.ico',
    '/search.svg',          # removed; must not linger
    '/venv/pyvenv.cfg',
    '/etc/weatherinkelvin.service',
    '/tests/conftest.py',
])
def test_other_files_not_served(get, path):
    assert get(path).status == 404


def test_static_file_lists_agree():
    """app.py, the nginx allowlist and deploy.sh must name the same files,
    or a file is missing in production or served when it shouldn't be."""
    nginx = (REPO / 'etc' / 'weatherinkelvin-com.nginx').read_text()
    allowed = re.search(r'location ~ \^/\(([^)]*)\)\$', nginx).group(1)
    nginx_files = {name.replace('\\.', '.') for name in allowed.split('|')}

    deploy = (REPO / 'deploy.sh').read_text()
    deployed = set(re.search(r'^APP_FILES="([^"]*)"', deploy, re.M).group(1).split())

    assert nginx_files == app_module.STATIC_FILES
    assert app_module.STATIC_FILES <= deployed
    for name in app_module.STATIC_FILES:
        assert (REPO / name).is_file(), name


@pytest.mark.parametrize('encoded, place', [
    ('London', 'London'),
    ('S%C3%A3o%20Paulo', 'São Paulo'),
    ('a%2Fb', 'a/b'),           # servers decode %2F before routing
    ('a%3Fb%23c', 'a?b#c'),
    ('100%25', '100%'),
])
def test_place_names_reach_api_intact(get, owm, encoded, place):
    r = get('/weather/' + encoded)
    assert r.status == 200
    assert owm.places == [place]
