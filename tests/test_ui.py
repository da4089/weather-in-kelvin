"""Browser test of the page: headless Firefox drives the real site.html and
site.js against the app with a fake OpenWeatherMap.

A harness page loads the site in an iframe, runs each scenario, and POSTs
what it saw to /report.  Firefox's --screenshot mode waits for the page to
finish loading, and the harness holds loading open (via /hold) until the
report is in.  Skipped if Firefox isn't installed.
"""

import json
import shutil
import subprocess
import threading
import time
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

import pytest

from conftest import FakeReply, app_module, sample_weather
from test_nginx import csp_header

# The production CSP, minus frame-ancestors (the harness frames the site),
# plus a report-uri so Firefox tells the test about every violation.
TEST_CSP = '; '.join(
    [d.strip() for d in csp_header().split(';') if not d.strip().startswith('frame-ancestors')]
    + ['report-uri /csp-report'])

FIREFOX = shutil.which('firefox')
pytestmark = pytest.mark.skipif(not FIREFOX, reason='needs Firefox for the browser test')

HARNESS = r'''<!DOCTYPE html>
<html><head><meta charset="utf-8"></head><body>
<iframe id="f" src="/" style="width:1200px;height:900px"></iframe>
<img src="/hold" alt="">
<script>
const results = {};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(cond, ms = 5000) {
  const start = Date.now();
  while (!cond()) {
    if (Date.now() - start > ms) throw new Error('timed out waiting');
    await sleep(20);
  }
}
document.getElementById('f').addEventListener('load', async (e) => {
  const d = e.target.contentDocument;
  const $ = (id) => d.getElementById(id);
  const visible = () => ['empty', 'loading', 'result', 'message'].filter((id) => !$(id).hidden);
  const field = (n) => d.querySelector(`[data-field="${n}"]`).textContent;
  const submit = (place) => { $('city-input').value = place; $('search').requestSubmit(); };
  const search = async (place) => { submit(place); await until(() => $('loading').hidden); };
  const message = () => ({ visible: visible(), cls: $('message').className,
                           title: $('message-title').textContent, doctitle: d.title });
  try {
    results.initial = visible();

    submit('   ');
    await sleep(200);
    results.blank = visible();

    await search('Toowoomba');
    results.result = {
      visible: visible(), name: field('name'), country: field('country'), desc: field('desc'),
      temp: field('temp'), feels: field('feels'), min: field('min'), max: field('max'),
      humidity: field('humidity'), pressure: field('pressure'), wind: field('wind'),
      clouds: field('clouds'), marker: $('range-marker').style.left,
      rangeHidden: $('range').hidden, title: d.title,
    };

    await search('<img src=x onerror="parent.xss=1">');
    await sleep(100);
    results.xss = { name: field('name'), imgs: $('result').querySelectorAll('img').length,
                    fired: Boolean(window.xss) };

    await search('Sparse');
    results.sparse = { visible: visible(), wind: field('wind'), clouds: field('clouds'),
                       country: field('country'), rangeHidden: $('range').hidden };

    await search('Nowhere');
    results.notfound = message();
    await search('Busy');
    results.busy = message();
    await search('Broken');
    results.broken = message();

    // A slow reply must not replace a newer one.
    submit('Slowtown');
    await sleep(100);
    await search('Fastville');
    await sleep(1500);
    results.stale = { name: field('name') };

    d.querySelector('.chip').click();
    await until(() => $('loading').hidden);
    results.chip = { input: $('city-input').value, name: field('name') };

    await search('a/b?c#d %25');
  } catch (err) {
    results.error = String(err);
  }
  await sleep(300);   // let any CSP violation reports arrive first
  await fetch('/report', { method: 'POST', body: JSON.stringify(results) });
});
</script></body></html>'''


def fake_owm(place):
    if place == 'Nowhere':
        return FakeReply(404)
    if place == 'Busy':
        return FakeReply(429)
    if place == 'Broken':
        return FakeReply(500)
    if place == 'Sparse':
        return FakeReply(200, {'name': 'Sparse', 'main': {'temp': 280.0}})
    if place == 'Slowtown':
        time.sleep(1)
    data = sample_weather(name=place, temp=288.4)
    data['sys'] = {'country': 'AU'}
    data['wind'] = {'speed': 4.63}
    data['clouds'] = {'all': 100}
    return FakeReply(200, data)


class _ThreadingServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope='module')
def report(tmp_path_factory):
    """Run the harness once in Firefox; every test checks part of its report."""
    patch = pytest.MonkeyPatch()
    owm_calls = []

    def fake_get(url, params=None, timeout=None):
        owm_calls.append(params['q'])
        return fake_owm(params['q'])

    patch.setattr(app_module.requests, 'get', fake_get)
    patch.chdir(app_module.__file__.rsplit('/', 1)[0])
    app_module._cache.clear()
    app_module._upstream_calls.clear()

    done = threading.Event()
    csp_reports = []
    received = {}

    def wrapper(environ, start_response):
        path = environ['PATH_INFO']
        if path == '/harness.html':
            start_response('200 OK', [('Content-Type', 'text/html; charset=utf-8')])
            return [HARNESS.encode()]
        if path == '/report':
            size = int(environ.get('CONTENT_LENGTH') or 0)
            received.update(json.loads(environ['wsgi.input'].read(size)))
            done.set()
            start_response('204 No Content', [])
            return [b'']
        if path == '/hold':
            done.wait(30)
            start_response('204 No Content', [])
            return [b'']
        if path == '/csp-report':
            size = int(environ.get('CONTENT_LENGTH') or 0)
            csp_reports.append(environ['wsgi.input'].read(size).decode())
            start_response('204 No Content', [])
            return [b'']

        def with_csp(status, headers, exc_info=None):
            return start_response(status, headers + [('Content-Security-Policy', TEST_CSP)], exc_info)
        return app_module.application(environ, with_csp)

    server = make_server('127.0.0.1', 0, wrapper,
                         server_class=_ThreadingServer, handler_class=_QuietHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = tmp_path_factory.mktemp('firefox-profile')
    try:
        subprocess.run(
            [FIREFOX, '--headless', '--no-remote', '--profile', str(profile),
             '--window-size', '1280,1000', '--screenshot', str(profile / 'shot.png'),
             f'http://127.0.0.1:{server.server_port}/harness.html'],
            capture_output=True, timeout=90)
    finally:
        server.shutdown()
        patch.undo()
        app_module._cache.clear()
        app_module._upstream_calls.clear()

    assert done.is_set(), 'harness never reported back'
    received['owm_calls'] = owm_calls
    received['csp_reports'] = csp_reports
    return received


def test_page_works_under_production_csp(report):
    assert report['csp_reports'] == []


def test_harness_ran_without_errors(report):
    assert 'error' not in report, report.get('error')


def test_first_visit_shows_welcome(report):
    assert report['initial'] == ['empty']


def test_blank_search_does_nothing(report):
    assert report['blank'] == ['empty']
    assert '' not in report['owm_calls'] and '   ' not in report['owm_calls']


def test_result_fields(report):
    r = report['result']
    assert r['visible'] == ['result']
    assert (r['name'], r['country'], r['desc']) == ('Toowoomba', 'AU', 'overcast clouds')
    # 288.4 -> 288.5, 283.8 -> 284, 287.2 -> 287, 289.2 -> 289 (rounded by the app)
    assert (r['temp'], r['feels'], r['min'], r['max']) == ('288.5', '284', '287', '289')
    assert (r['humidity'], r['pressure'], r['wind'], r['clouds']) == ('80', '1019', '4.6', '100')
    assert r['title'].startswith('Toowoomba: 288.5 K')


def test_range_marker_position(report):
    # (288.5 - 287) / (289 - 287) = 75%
    assert report['result']['marker'] == '75%'
    assert report['result']['rangeHidden'] is False


def test_html_in_place_name_is_shown_as_text(report):
    x = report['xss']
    assert x['name'].startswith('<img')
    assert x['imgs'] == 0
    assert x['fired'] is False


def test_missing_values_shown_as_dash(report):
    s = report['sparse']
    assert s['visible'] == ['result']
    assert (s['wind'], s['clouds'], s['country']) == ('–', '–', '')
    assert s['rangeHidden'] is True


def test_not_found_message(report):
    m = report['notfound']
    assert m['visible'] == ['message']
    assert 'error' in m['cls']
    assert m['title'] == 'No weather found for “Nowhere”'
    assert m['doctitle'] == 'Weather in Kelvin'


def test_rate_limited_message(report):
    m = report['busy']
    assert 'warn' in m['cls'] and m['title'] == 'Too many searches'


def test_service_error_message(report):
    m = report['broken']
    assert 'warn' in m['cls'] and m['title'] == 'Weather service unavailable'


def test_slow_reply_does_not_replace_newer_one(report):
    assert report['stale']['name'] == 'Fastville'
    assert 'Slowtown' in report['owm_calls']


def test_example_chip_searches(report):
    assert report['chip'] == {'input': 'Toowoomba', 'name': 'Toowoomba'}


def test_special_characters_reach_api(report):
    assert 'a/b?c#d %25' in report['owm_calls']
