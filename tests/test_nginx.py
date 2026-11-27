"""Checks on etc/weatherinkelvin-com.nginx that nginx -t can't make."""

import re

import pytest

from conftest import REPO

CONFIG = (REPO / 'etc' / 'weatherinkelvin-com.nginx').read_text()

SECURITY_HEADERS = [
    'Strict-Transport-Security',
    'Content-Security-Policy',
    'X-Content-Type-Options',
    'Referrer-Policy',
    'Permissions-Policy',
    'X-Frame-Options',
    'Cross-Origin-Opener-Policy',
]


def blocks(text, opener):
    """Yield the body of each `opener ... { ... }` block, matching braces."""
    for match in re.finditer(opener, text):
        start = text.index('{', match.end() - 1) + 1
        depth, i = 1, start
        while depth:
            depth += {'{': 1, '}': -1}.get(text[i], 0)
            i += 1
        yield match.group(0), text[start:i - 1]


def strip_comments(text):
    return re.sub(r'#[^\n]*', '', text)


def main_server():
    for _, body in blocks(strip_comments(CONFIG), r'\bserver\s*\{'):
        if re.search(r'server_name\s+weatherinkelvin\.com;', body) and 'listen 443' in body:
            return body
    raise AssertionError('main HTTPS server block not found')


def csp_header():
    return re.search(r'add_header Content-Security-Policy "([^"]*)"', CONFIG).group(1)


@pytest.mark.parametrize('header', SECURITY_HEADERS)
def test_security_header_set_always(header):
    assert re.search(rf'add_header {header} "[^"]+" always;', main_server()), header


def test_no_location_overrides_headers():
    """An add_header inside a location silently drops every server-level one."""
    for opener, body in blocks(main_server(), r'\blocation\b[^{]*\{'):
        assert 'add_header' not in body, opener


def test_csp_is_strict():
    directives = dict(d.strip().split(' ', 1) for d in csp_header().split(';'))
    assert directives['default-src'] == "'none'"
    assert directives['script-src'] == "'self'"
    assert directives['frame-ancestors'] == "'none'"
    assert 'unsafe-inline' not in csp_header()
    assert 'unsafe-eval' not in csp_header()


def test_acme_challenge_served_from_webroot():
    """Let's Encrypt renewal needs these files; the allowlist once blocked them."""
    locations = dict(blocks(main_server(), r'\blocation\b[^{]*\{'))
    opener = next(o for o in locations if '/.well-known/acme-challenge/' in o)
    assert '^~' in opener
    assert 'try_files $uri =404;' in locations[opener]


def test_no_http2_without_asking():
    """HTTP/2 was turned off on purpose; re-enabling is a deliberate decision."""
    assert 'http2' not in strip_comments(CONFIG)
