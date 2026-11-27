def fill_limit(get, app):
    for i in range(app.UPSTREAM_LIMIT):
        assert get(f'/weather/city{i}').status == 200


def test_upstream_calls_capped(get, owm, app):
    fill_limit(get, app)
    r = get('/weather/one-too-many')
    assert r.status == 503
    assert r.headers['Retry-After'] == str(app.UPSTREAM_WINDOW)
    assert len(owm.calls) == app.UPSTREAM_LIMIT


def test_cache_hits_served_while_limited(get, owm, app):
    fill_limit(get, app)
    r = get('/weather/city0')
    assert (r.status, r.headers['X-Cache']) == (200, 'HIT')


def test_limit_resets_after_window(get, owm, app, clock):
    fill_limit(get, app)
    assert get('/weather/extra').status == 503
    clock.advance(app.UPSTREAM_WINDOW)
    assert get('/weather/extra').status == 200


def test_window_slides(get, owm, app, clock):
    """Calls drop out of the count one by one as they age."""
    get('/weather/early')
    clock.advance(30)
    for i in range(app.UPSTREAM_LIMIT - 1):
        get(f'/weather/later{i}')
    assert get('/weather/blocked').status == 503
    clock.advance(30)            # 'early' is now outside the window
    assert get('/weather/allowed').status == 200
    assert get('/weather/blocked-again').status == 503


def test_refused_lookup_not_cached(get, owm, app, clock):
    fill_limit(get, app)
    get('/weather/extra')
    clock.advance(app.UPSTREAM_WINDOW)
    r = get('/weather/extra')
    assert (r.status, r.headers['X-Cache']) == (200, 'MISS')
