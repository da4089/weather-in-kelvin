import pytest

from conftest import REPO


@pytest.mark.parametrize('path, filename', [
    ('/', 'site.html'),
    ('/site.js', 'site.js'),
    ('/site.css', 'site.css'),
    ('/search.svg', 'search.svg'),
])
def test_static_files_served(get, path, filename):
    r = get(path)
    assert r.status == 200
    assert r.body == (REPO / filename).read_bytes()


@pytest.mark.parametrize('path', [
    '/app.py',
    '/requirements.txt',
    '/deploy.sh',
    '/venv/pyvenv.cfg',
    '/etc/weatherinkelvin.service',
])
def test_other_files_not_served(get, path):
    assert get(path).status == 404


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
