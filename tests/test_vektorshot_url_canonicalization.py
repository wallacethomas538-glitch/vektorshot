"""VektorShot URL canonicalization tests — Big Chat finding, Dec 17, 2026.

_check_resource_url() used to refuse only the exact lowercase
spellings "http://", "https://" and "//". Chromium's WHATWG URL
parser canonicalizes far more than that: it lowercases the scheme,
treats a backslash as a slash for special schemes, and tolerates a
missing, single, or mixed slash run after the scheme. A read-only
investigation against an isolated localhost probe server confirmed
31 forms accepted by BOTH gates and actually fetched by Chromium,
plus 2 https: variants that made actual TLS connection attempts
(evidence: verification/url-canonicalization/).

The fix makes the decision independent of slash spelling: any URL
with a scheme is refused except the one exact allowlisted Tailwind
CDN URL (deny-by-default -- mailto:/tel:/blob:/about: included; no
existing test or generated page needs them), and scheme-relative
URLs whose first two characters are any mix of slash and backslash
are refused. Local references pass.

No live model calls, no keys, no network in these tests.
"""

import pytest

from vektorshot import check_html, generate_page_direct

BASE = ("<!DOCTYPE html><html><head><title>t</title></head>"
        "<body>{body}</body></html>")

EVIL = "evil.example"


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


EXT = {"external-asset"}
UNSAFE = {"unsafe-url-scheme"}


# --- Confirmed fetching bypasses: quoted CSS url() -----------------------
# Raw CSS exactly as written; in a CSS string "\\" decodes to one
# backslash in the URL value, "\\\\" to two.

QUOTED_URL_FORMS = [
    f'url("http:/{EVIL}/x.png")',            # single slash
    f'url("http:{EVIL}/x.png")',             # no slash
    rf'url("http:\\{EVIL}\\x.png")',         # escaped backslash
    rf'url("http:\\\\{EVIL}\\\\x.png")',     # double-backslash value
    rf'url("http:/\\{EVIL}/x.png")',         # slash-backslash
    rf'url("http:\\/{EVIL}\\x.png")',        # backslash-slash
    rf'url("http:\/{EVIL}\/x.png")',         # escaped slash
    f'url("http:///{EVIL}/x.png")',          # triple slash
    f'url("https:/{EVIL}/x.png")',           # https single slash
    f'url("HTTP://{EVIL}/x.png")',           # uppercase scheme
    f'url("Http:/{EVIL}/x.png")',            # mixed-case scheme
    f'url("HTTPS:/{EVIL}/x.png")',           # uppercase https, 1 slash
]


def test_quoted_css_url_canonicalization_refused():
    for form in QUOTED_URL_FORMS:
        assert_refused(style_block(f"div{{background:{form}}}"),
                       "not allowlisted", EXT)


def test_unquoted_css_url_canonicalization_refused():
    forms = [
        f"url(http:/{EVIL}/x.png)",
        f"url(http:{EVIL}/x.png)",
        rf"url(http:\\{EVIL}\\x.png)",
        rf"url(http:\\\\{EVIL}\\\\x.png)",
        rf"url(http:/\\{EVIL}/x.png)",
        rf"url(http:\/{EVIL}\/x.png)",
        f"url(HTTP://{EVIL}/x.png)",
    ]
    for form in forms:
        assert_refused(style_block(f"div{{background:{form}}}"),
                       "not allowlisted", EXT)


def test_inline_style_canonicalization_refused():
    assert_refused(
        f"<div style=\"background:url('http:/{EVIL}/x.png')\">x</div>",
        "not allowlisted", EXT)


# --- Confirmed fetching bypasses: image-set string URLs ------------------

def test_image_set_canonicalization_refused():
    forms = [
        f'image-set("http:/{EVIL}/x.png" 1x)',
        f'image-set("http:{EVIL}/x.png" 1x)',
        rf'image-set("http:\\{EVIL}\\x.png" 1x)',
        rf'image-set("http:\\\\{EVIL}\\\\x.png" 1x)',
        f"-webkit-image-set('http:/{EVIL}/x.png' 1x)",
        rf"-webkit-image-set('http:\\{EVIL}\\x.png' 1x)",
        f'image-set("HTTP://{EVIL}/x.png" 1x)',
    ]
    for form in forms:
        assert_refused(style_block(f"div{{background:{form}}}"),
                       "not allowlisted", EXT)


# --- Confirmed fetching bypasses: @import --------------------------------

def test_import_canonicalization_refused():
    forms = [
        f'@import "http:/{EVIL}/x.css";',
        f'@import "http:{EVIL}/x.css";',
        rf'@import "http:\\{EVIL}\\x.css";',
        f'@import url("HTTP://{EVIL}/x.css");',
    ]
    for form in forms:
        assert_refused(style_block(form + " div{color:red}"),
                       "not allowlisted", EXT)


# --- Confirmed fetching bypasses: HTML attribute path --------------------
# In attributes a backslash is literal; WHATWG parsing still treats
# it as a slash for special schemes.

def test_img_src_canonicalization_refused():
    srcs = [
        f"http:/{EVIL}/x.png",
        f"http:{EVIL}/x.png",
        rf"http:\\{EVIL}\x.png",
        rf"http:/\{EVIL}/x.png",
        f"HTTP://{EVIL}/x.png",
        f"https:{EVIL}/x.png",
    ]
    for src in srcs:
        assert_refused(f'<img src="{src}">', "not allowlisted", EXT)


def test_href_and_srcset_canonicalization_refused():
    assert_refused(f'<a href="http:/{EVIL}/page">x</a>',
                   "not allowlisted", EXT)
    assert_refused(f'<img srcset="http:{EVIL}/x.png 1x">',
                   "not allowlisted", EXT)


# --- Scheme-relative backslash forms (fetch under an http base) ----------

def test_scheme_relative_backslash_refused():
    # Attribute values: literal backslashes.
    for src in [rf"\\{EVIL}\x.png", rf"/\{EVIL}/x.png",
                rf"\/{EVIL}/x.png", f"//{EVIL}/x.png"]:
        assert_refused(f'<img src="{src}">', "not allowlisted", EXT)
    # CSS strings: "\\" decodes to one backslash in the value.
    for form in [rf'url("\\\\{EVIL}\\x.png")',
                 rf'url("/\\{EVIL}/x.png")',
                 rf'url("\\/{EVIL}/x.png")']:
        assert_refused(style_block(f"div{{background:{form}}}"),
                       "not allowlisted", EXT)


# --- Other external schemes, every spelling -------------------------------

def test_other_external_schemes_refused():
    for src in [f"ftp://{EVIL}/x", f"ftp:{EVIL}/x",
                f"ws://{EVIL}/x", f"wss:/{EVIL}/x",
                "file:///etc/passwd", "file:/etc/passwd",
                "FILE:///etc/passwd"]:
        assert_refused(f'<img src="{src}">', "not allowlisted", EXT)
    assert_refused(style_block(f'div{{background:url("ftp:{EVIL}/x")}}'),
                   "not allowlisted", EXT)


# --- Deny-by-default: no scheme is allowed but the exact CDN --------------
# Decision (Dec 17, 2026): mailto:/tel: are NOT preserved -- no
# existing test requires them and a screenshot rebuild must not emit
# them. Documented in _check_resource_url().

def test_non_external_schemes_denied_by_default():
    for href in ["mailto:someone@example.com", "tel:+18035550100",
                 "blob:https://example.com/1234", "about:blank",
                 "chrome://settings", "sms:+18035550100"]:
        assert_refused(f'<a href="{href}">x</a>',
                       "unsafe URL scheme", UNSAFE)


def test_dangerous_schemes_still_refused():
    assert_refused('<a href="javascript:alert(1)">x</a>',
                   "javascript", {"javascript-href"})
    assert_refused('<img src="data:image/png;base64,AAAA">',
                   "unsafe URL scheme", UNSAFE)
    assert_refused(style_block(
        'div{background:url("vbscript:msgbox(1)")}'),
        "unsafe URL scheme", UNSAFE)


# --- Allowlist: exact Tailwind CDN only, no canonicalized variants --------

def test_tailwind_cdn_exact_allowed_variants_refused():
    assert_allowed('<script src="https://cdn.tailwindcss.com"></script>')
    for src in ["https:/cdn.tailwindcss.com",
                "HTTPS://cdn.tailwindcss.com",
                "https://cdn.tailwindcss.com/",
                "https://cdn.tailwindcss.com?x=1",
                "https://cdn.tailwindcss.com.evil.example",
                rf"https:\\cdn.tailwindcss.com"]:
        assert_refused(f'<img src="{src}">', "not allowlisted", EXT)


# --- Local positive controls ----------------------------------------------

def test_local_references_allowed():
    for src in ["local.png", "./local.png", "../local.png",
                "/local.png", "images/local.png", "#fragment",
                "?query=1", "page.html", "page.html?x=1:2",
                "./a:b.png", "/a:b.png"]:
        assert_allowed(f'<img src="{src}">')
    assert_allowed('<a href="#top">x</a>')
    assert_allowed('<a href="page.html#sec:1">x</a>')


def test_local_css_allowed():
    assert_allowed(style_block('div{background:url("local.png")}'))
    assert_allowed(style_block("div{background:url(local.png)}"))
    assert_allowed(style_block(
        'div{background:image-set("local.png" 1x, "local2.png" 2x)}'))
    assert_allowed(style_block(
        "div{background:-webkit-image-set('local.png' 1x)}"))
    assert_allowed(style_block('@import "local.css"; div{color:red}'))
    assert_allowed(style_block(
        'div{background:url("/local.png")}'))
