# Copyright (C) 2022-2026, Mags Industries

import os
import threading
import time
from collections import OrderedDict, deque

from bottle import Bottle, abort, response, run, static_file
import requests


WEATHER_API = 'https://api.openweathermap.org/data/2.5/weather'

# Set in the environment, never in this file.  Fails at startup if missing.
API_KEY = os.environ['OWM_API_KEY']

# Seconds to wait for OpenWeatherMap before giving up.
API_TIMEOUT = 10

# Results cache.  Each gunicorn worker has its own.
CACHE_TTL = 600         # seconds to keep a found place's weather
CACHE_MISS_TTL = 60     # seconds to remember a place OpenWeatherMap doesn't know
CACHE_SIZE = 1000       # entries; least recently used are dropped first

# Cap on calls to OpenWeatherMap, per gunicorn worker.  With 3 workers this
# is at most 45 calls/minute, under the free plan's 60/minute.  Cache hits
# don't count.
UPSTREAM_LIMIT = 15
UPSTREAM_WINDOW = 60    # seconds

_lock = threading.Lock()
_cache = OrderedDict()  # key -> (expiry time, HTTP status, data)
_upstream_calls = deque()

# Files served as-is.  Keep in step with the nginx allowlist in
# etc/weatherinkelvin-com.nginx and APP_FILES in deploy.sh (a test checks).
STATIC_FILES = {'site.html', 'site.js', 'site.css', 'favicon.svg'}

application = app = Bottle()


@app.route('/')
def home():
    return static_file('site.html', '')


@app.route('/<name>')
def get_static(name: str):
    if name not in STATIC_FILES:
        abort(404)
    return static_file(name, '')


def round_temp(container: dict, name: str):
    value = container.get(name)
    if value is not None:
        fraction = value % 1
        if fraction < 0.25:
            result = int(value)
        elif fraction < 0.75:
            result = int(value) + 0.5
        else:
            result = int(value) + 1
        container[name] = result
    return


def cache_key(place: str) -> str:
    """Treat 'London', 'london' and ' London ' as the same place."""
    return ' '.join(place.split()).casefold()


def cache_get(key: str):
    with _lock:
        entry = _cache.get(key)
        if entry is None:
            return None
        if entry[0] <= time.monotonic():
            del _cache[key]
            return None
        _cache.move_to_end(key)
        return entry


def cache_put(key: str, ttl: int, status: int, data):
    with _lock:
        _cache[key] = (time.monotonic() + ttl, status, data)
        _cache.move_to_end(key)
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)


def upstream_allowed() -> bool:
    """Record an upstream call if under the limit; False if over it."""
    with _lock:
        now = time.monotonic()
        while _upstream_calls and _upstream_calls[0] <= now - UPSTREAM_WINDOW:
            _upstream_calls.popleft()
        if len(_upstream_calls) >= UPSTREAM_LIMIT:
            return False
        _upstream_calls.append(now)
        return True


# ':path' because servers decode %2F back to '/' before routing.
@app.route('/weather/<place:path>')
def get_weather(place: str):

    key = cache_key(place)
    cached = cache_get(key)
    if cached is not None:
        response.set_header('X-Cache', 'HIT')
        _, status, data = cached
        response.status = status
        return data

    response.set_header('X-Cache', 'MISS')

    if not upstream_allowed():
        print(f'WARNING: upstream rate limit reached; refused "{place}"')
        response.status = 503
        response.set_header('Retry-After', str(UPSTREAM_WINDOW))
        return

    # Try to find weather for the supplied place.
    try:
        weather = requests.get(WEATHER_API,
                               params={'q': place, 'appid': API_KEY},
                               timeout=API_TIMEOUT)
    except requests.RequestException as e:
        print(f'ERROR: request failed fetching data for "{place}": {e.__class__.__name__}')
        response.status = 502
        return

    if weather.status_code == 404:
        # Unknown place: remember briefly so repeats don't use up the quota.
        cache_put(key, CACHE_MISS_TTL, 404, None)
        response.status = 404
        return

    if weather.status_code != 200:
        # Key, quota or service problems: never cached, so recovery is immediate.
        print(f'ERROR: status {weather.status_code} fetching data for "{place}"')
        response.status = weather.status_code
        return

    # Round temperatures to 0.5 K
    data = weather.json()
    main = data.get('main')
    if main:
        round_temp(main, "temp")
        round_temp(main, "feels_like")
        round_temp(main, "temp_min")
        round_temp(main, "temp_max")

    cache_put(key, CACHE_TTL, 200, data)
    return data


if __name__ == "__main__":
    run(app=app, host='localhost', port=8080, debug=True)
