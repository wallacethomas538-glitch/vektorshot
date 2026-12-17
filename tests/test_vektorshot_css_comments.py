"""VektorShot CSS comment-tokenization tests — Big Chat HOLD /
FIX FIRST review of follow-up 3 (7836b88), Dec 17, 2026.

Big Chat asked for investigation of comment-split keywords
(u/**/rl(...), @im/**/port ..., url/**/(...)), actual browser
negative controls, both gates rejecting every confirmed unsafe
case, safe local CSS preserved, and standards-compliant parsing
considered over regex scanning.

Browser facts (actual headless Chromium, local probe server,
Dec 17, 2026 — script and results in
verification/css-comment-tokenization/): the three split forms
fetch NOTHING (a comment separates identifiers), and neither does
url(/**/x.png). Comments between tokens DO fetch:
@import/**/url(x), @import/**/"x", background:/**/url(x), and
url("x"/**/) — the last was ACCEPTED by both gates on 7836b88
(negative control verified before this fix), because the regex
demanded ")" right after optional whitespace following a quoted
URL. The fix tokenizes CSS per CSS Syntax 3 (vektorshot/
css_syntax.py) as the primary scan, keeps the regexes as a
backstop, and additionally scans comment-joined text so the split
forms are refused when their target is external or unsafe
(defense in depth), while safe local targets still pass.

No live model calls, no keys, no network in these tests.
"""

import pytest

from vektorshot import check_html, generate_page_direct
from vektorshot.css_syntax import strip_css_comments, tokenize_css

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


# --- Tokenizer: what a browser sees ---------------------------------------

def test_tokenizer_comment_splits_identifiers():
    kinds = [(t.kind, t.value)
             for t in tokenize_css("u/**/rl(x.png)")]
    assert kinds[0] == ("ident", "u")
    assert kinds[1] == ("function", "rl")
    kinds = [(t.kind, t.value)
             for t in tokenize_css('@im/**/port "x.css"')]
    assert kinds[0] == ("at-keyword", "im")
    kinds = [(t.kind, t.value)
             for t in tokenize_css("url/**/(x.png)")]
    assert kinds[0] == ("ident", "url")


def test_tokenizer_comment_between_tokens_is_invisible():
    tokens = tokenize_css('url("x.png"/**/)')
    assert [(t.kind, t.value) for t in tokens] == [
        ("function", "url"), ("string", "x.png"), (")", "")]
    tokens = tokenize_css("@import/**/url(x.css)")
    assert [(t.kind, t.value) for t in tokens] == [
        ("at-keyword", "import"), ("url", "x.css")]


def test_tokenizer_unquoted_url_comment_is_literal():
    # Inside an unquoted url token /* is URL text, not a comment:
    # Chromium fetched "x.png/**/".
    tokens = tokenize_css("url(x.png/**/)")
    assert [(t.kind, t.value) for t in tokens] == [
        ("url", "x.png/**/")]


def test_strip_comments_respects_strings():
    assert strip_css_comments("content:'/*';color:red") == \
        "content:'/*';color:red"
    assert strip_css_comments("u/**/rl(x)") == "url(x)"


# --- Confirmed fetching bypass on 7836b88: comment after quoted URL ------

def test_url_quoted_comment_after_refused():
    # Chromium fetches every one of these; both gates accepted
    # them on follow-up-3 7836b88.
    cases = [
        'div{background:url("https://evil.example/x.png"/**/)}',
        "div{background:url('https://evil.example/x.png' /*c*/)}",
        '@import url("https://evil.example/x.css"/**/);',
    ]
    for css in cases:
        assert_refused(style_block(css),
                       "not allowlisted", {"external-asset"})
    assert_refused(
        style_block('div{background:url("javascript:alert(1)"/**/)}'),
        "unsafe URL scheme", {"unsafe-url-scheme"})
    assert_refused(
        '<div style=\'background:url("https://evil.example/x.png"'
        '/**/)\'>x</div>',
        "not allowlisted", {"external-asset"})


# --- Comment-split keywords: no fetch in Chromium, refused anyway --------

def test_comment_split_url_external_refused():
    cases = [
        "div{background:u/**/rl(https://evil.example/x.png)}",
        "div{background:url/**/(https://evil.example/x.png)}",
        "div{background:u/**/rl(//evil.example/x.png)}",
    ]
    for css in cases:
        assert_refused(style_block(css),
                       "not allowlisted", {"external-asset"})
    assert_refused(
        '<div style="background:u/**/rl(https://evil.example/x.png)">'
        "x</div>", "not allowlisted", {"external-asset"})


def test_comment_split_import_external_refused():
    cases = [
        '@im/**/port "https://evil.example/x.css";',
        "@im/**/port url(https://evil.example/x.css);",
        '@/**/import "https://evil.example/x.css";',
    ]
    for css in cases:
        assert_refused(style_block(css),
                       "not allowlisted", {"external-asset"})


def test_comment_split_dangerous_scheme_refused():
    cases = [
        "div{background:u/**/rl(javascript:alert(1))}",
        "div{background:url/**/(javascript:alert(1))}",
        '@im/**/port "javascript:alert(1)";',
        "div{background:u/**/rl(data:image/png;base64,AAAA)}",
    ]
    for css in cases:
        assert_refused(style_block(css),
                       "unsafe URL scheme", {"unsafe-url-scheme"})


def test_escape_plus_comment_split_refused():
    cases = [
        r"div{background:u/**/r\6c(https://evil.example/x.png)}",
        r"div{background:\75/**/rl(https://evil.example/x.png)}",
        r'@im/**/port "\68ttps://evil.example/x.css";',
    ]
    for css in cases:
        assert_refused(style_block(css),
                       "not allowlisted", {"external-asset"})


# --- Positive controls: safe local CSS must still pass both gates --------

def test_safe_local_css_allowed():
    assert_allowed(style_block(
        "div{color:#fff;width:10px;background:url(local.png)}"))
    assert_allowed(style_block(
        'div{background:url("local.png"/**/)}'))
    assert_allowed(style_block('@import "local.css";'))
    assert_allowed(style_block(
        "/* theme */ div{background:url(bg.png)}"))
    assert_allowed(style_block(
        "div{content:'/*';background:url(bg.png)}"))


def test_comment_split_local_allowed():
    # The split spellings are invalid CSS and fetch nothing; with
    # a safe local target they are not refused (only external or
    # unsafe joined targets are).
    assert_allowed(style_block(
        "div{background:u/**/rl(local.png)}"))
    assert_allowed(style_block('@im/**/port "local.css";'))
    assert_allowed(style_block(
        "div{background:url/**/(local.png)}"))
