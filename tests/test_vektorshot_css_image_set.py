"""VektorShot CSS string-URL image function tests — gap found by
independent testing of fix/css-comment-tokenization (c5f4041),
Dec 17, 2026.

background:image-set("https://evil.example/x.png" 1x) -- the
string form, no url() anywhere -- was allowed by both gates
while Chromium fetches it. Browser facts (actual headless
Chromium, local probe server, Dec 17, 2026 — script and results
in verification/css-image-set/): image-set() and
-webkit-image-set() fetch a bare string argument, including the
typed form image-set("x.png" type("image/png") 1x).
cross-fade() / -webkit-cross-fade(), image(), element(), and
@font-face src() fetched nothing as bare strings in Chromium
(-webkit-cross-fade(url(...), url(...), 50%) does fetch, and
was already gated through its url tokens), but their string
argument is a URL in the specs, so external/unsafe strings in
them are refused as defense in depth. Safe local strings pass.
paint() / attr() take no URL string and are not scanned.

No live model calls, no keys, no network in these tests.
"""

import pytest

from vektorshot import check_html, generate_page_direct

BASE = ("<!DOCTYPE html><html><head><title>t</title></head>"
        "<body>{body}</body></html>")


def assert_refused(body, match, codes):
    """Both gates must refuse the same unsafe HTML."""
    html = BASE.format(body=body)
    with pytest.raises(ValueError, match=match):
        generate_page_direct(html)
    report = check_html(html)
    assert not report.passed
    found = {issue.code for issue in report.issues}
    assert codes & found, f"expected one of {codes}, got {found}"


def assert_allowed(body):
    """Both gates must accept the same safe HTML."""
    html = BASE.format(body=body)
    page = generate_page_direct(html)
    assert check_html(page.html).passed


def style_block(css):
    return f"<style>{css}</style><div>x</div>"


# --- Confirmed fetching gap on c5f4041: image-set string form -----------

def test_image_set_string_external_refused():
    cases = [
        'div{background:image-set("https://evil.example/x.png" 1x)}',
        "div{background:image-set('https://evil.example/x.png' 1x)}",
        'div{background:-webkit-image-set('
        '"https://evil.example/x.png" 1x)}',
        'div{background:IMAGE-SET("//evil.example/x.png" 1x)}',
        # A later candidate fetches on other displays even when
        # this one would pick the local 1x.
        'div{background:image-set("local.png" 1x, '
        '"https://evil.example/x2.png" 2x)}',
        'div{background:image-set('
        '"https://evil.example/x.png" type("image/png") 1x)}',
    ]
    for css in cases:
        assert_refused(style_block(css),
                       "not allowlisted", {"external-asset"})
    assert_refused(
        '<div style="background:image-set('
        "'https://evil.example/x.png' 1x)\">x</div>",
        "not allowlisted", {"external-asset"})


def test_image_set_string_unsafe_scheme_refused():
    cases = [
        'div{background:image-set("javascript:alert(1)" 1x)}',
        'div{background:image-set("data:image/png;base64,AAAA" 1x)}',
    ]
    for css in cases:
        assert_refused(style_block(css),
                       "unsafe URL scheme", {"unsafe-url-scheme"})


def test_image_set_escape_and_comment_split_refused():
    # Escape-encoded function name: the tokenizer decodes it.
    # Comment-split name: invalid CSS, fetches nothing in
    # Chromium, refused via the comment-joined scan anyway.
    cases = [
        r'div{background:\69mage-set("https://evil.example/x.png" 1x)}',
        'div{background:image/**/-set('
        '"https://evil.example/x.png" 1x)}',
    ]
    for css in cases:
        assert_refused(style_block(css),
                       "not allowlisted", {"external-asset"})


# --- Audit: similar string-URL functions, defense in depth --------------

def test_similar_string_url_functions_external_refused():
    # None of these fetched a bare string in Chromium; the
    # string is a URL in the specs, so external is refused.
    cases = [
        'div{background:cross-fade('
        '"https://evil.example/x.png" 50%, url(local.png))}',
        'div{background:-webkit-cross-fade('
        '"https://evil.example/x.png", url(local.png), 50%)}',
        'div{background:image("https://evil.example/x.png")}',
        'div{background:element("https://evil.example/x.png")}',
        '@font-face{font-family:x;'
        'src:src("https://evil.example/font.woff2")}',
        # Nested: image-set string inside cross-fade.
        'div{background:cross-fade(image-set('
        '"https://evil.example/x.png" 1x) 50%, url(local.png))}',
    ]
    for css in cases:
        assert_refused(style_block(css),
                       "not allowlisted", {"external-asset"})


# --- Positive controls: safe local CSS must still pass both gates --------

def test_safe_local_image_set_allowed():
    assert_allowed(style_block(
        'div{background:image-set("local.png" 1x, "local2.png" 2x)}'))
    assert_allowed(style_block(
        'div{background:image-set("local.png" type("image/png") 1x)}'))
    assert_allowed(style_block(
        "div{background:-webkit-image-set('local.png' 1x)}"))
    assert_allowed(style_block(
        'div{background:image-set(url(local.png) 1x)}'))
    assert_allowed(style_block(
        'div{background:cross-fade(url(local.png) 50%, '
        'url(local2.png))}'))
    assert_allowed(style_block(
        'div{background:linear-gradient(red, blue)}'))
