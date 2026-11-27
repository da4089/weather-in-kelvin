import pytest

from conftest import FakeReply, requests


def test_second_lookup_is_cached(get, owm):
    first = get('/weather/London')
    second = get('/weather/London')
    assert first.headers['X-Cache'] == 'MISS'
    assert second.headers['X-Cache'] == 'HIT'
    assert second.body == first.body
    assert len(owm.calls) == 1


@pytest.mark.parametrize('variant', ['london', 'LONDON', '%20London%20', 'London%20%20'])
def test_case_and_spaces_share_an_entry(get, owm, variant):
    get('/weather/London')
    assert get('/weather/' + variant).headers['X-Cache'] == 'HIT'
    assert len(owm.calls) == 1


def test_different_places_cached_separately(get, owm):
    get('/weather/London')
    r = get('/weather/Paris')
    assert r.headers['X-Cache'] == 'MISS'
    assert r.json()['name'] == 'Paris'


def test_found_place_expires(get, owm, clock, app):
    get('/weather/London')
    clock.advance(app.CACHE_TTL - 1)
    assert get('/weather/London').headers['X-Cache'] == 'HIT'
    clock.advance(2)
    assert get('/weather/London').headers['X-Cache'] == 'MISS'
    assert len(owm.calls) == 2


def test_unknown_place_cached_briefly(get, owm, clock, app):
    owm.handler = lambda q: FakeReply(404)
    get('/weather/Nowhere')
    r = get('/weather/Nowhere')
    assert (r.status, r.headers['X-Cache']) == (404, 'HIT')
    clock.advance(app.CACHE_MISS_TTL + 1)
    assert get('/weather/Nowhere').headers['X-Cache'] == 'MISS'
    assert len(owm.calls) == 2


@pytest.mark.parametrize('status', [400, 401, 429, 500, 503])
def test_api_errors_not_cached(get, owm, status):
    """Key or quota problems must clear as soon as they're fixed."""
    owm.handler = lambda q: FakeReply(status)
    get('/weather/London')
    r = get('/weather/London')
    assert (r.status, r.headers['X-Cache']) == (status, 'MISS')
    assert len(owm.calls) == 2


def test_network_failure_not_cached(get, owm):
    def fail(q):
        raise requests.ConnectionError('down')
    owm.handler = fail
    get('/weather/London')
    assert get('/weather/London').headers['X-Cache'] == 'MISS'


def test_cache_size_bounded_least_recently_used_dropped(get, owm, app, monkeypatch):
    monkeypatch.setattr(app, 'CACHE_SIZE', 3)
    for place in ['a', 'b', 'c']:
        get('/weather/' + place)
    get('/weather/a')            # touch 'a' so 'b' is now the oldest
    get('/weather/d')
    assert len(app._cache) == 3
    assert set(app._cache) == {'a', 'c', 'd'}
