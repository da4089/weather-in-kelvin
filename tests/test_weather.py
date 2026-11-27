from conftest import FakeReply, requests


def test_returns_weather_with_rounded_temperatures(get, owm):
    r = get('/weather/London')
    assert r.status == 200
    data = r.json()
    assert data['name'] == 'London'
    assert data['main']['temp'] == 280.5         # 280.3
    assert data['main']['feels_like'] == 275.5   # 275.7
    assert data['main']['temp_min'] == 279       # 279.1
    assert data['main']['temp_max'] == 281       # 281.1


def test_api_called_with_params_and_timeout(get, owm, app):
    get('/weather/London')
    call, = owm.calls
    assert call['url'] == app.WEATHER_API
    assert call['params'] == {'q': 'London', 'appid': 'test-key'}
    assert call['timeout'] == app.API_TIMEOUT


def test_query_injection_is_just_a_place_name(get, owm):
    """'&units=metric' must not become an extra API parameter."""
    get('/weather/London%26units%3Dmetric')
    call, = owm.calls
    assert call['params'] == {'q': 'London&units=metric', 'appid': 'test-key'}


def test_unknown_place_is_404(get, owm):
    owm.handler = lambda q: FakeReply(404)
    assert get('/weather/Nowhere').status == 404


def test_api_errors_passed_through(get, owm):
    owm.handler = lambda q: FakeReply(401)
    assert get('/weather/London').status == 401


def test_network_failure_is_502(get, owm):
    def fail(q):
        raise requests.ConnectionError('down')
    owm.handler = fail
    assert get('/weather/London').status == 502


def test_timeout_is_502(get, owm):
    def slow(q):
        raise requests.Timeout('slow')
    owm.handler = slow
    assert get('/weather/London').status == 502
