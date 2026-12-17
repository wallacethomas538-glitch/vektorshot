"""VektorShot Finding F4 tests — Dec 17, 2026.

Big Chat finding, confirmed by Mewsa with actual Chromium against
an isolated localhost probe: a quoted ">" in a preceding attribute
(title="a > b") blinded the adjacent-attribute regexes, whose
[^>]*? element bridge cannot cross it, while Chromium parsed the
quoted ">" as data and still fetched poster / object data /
background on load and fired the ping beacon on click. Both gates
allowed every form.

Fix: the same attributes are re-checked with an HTML tokenizer
(html.parser.HTMLParser); the regexes remain as backstops.

No live model calls, no keys, no network in these tests.
"""

import pytest

from vektorshot import check_html, generate_page_direct

BASE = ("<!DOCTYPE html><html><head><title>t</title></head>"
        "<body>{body}</body></html>")
EXT = "https://example.com"


def assert_refused(body):
    html = BASE.format(body=body)
    with pytest.raises(ValueError):
        generate_page_direct(html)
    assert not check_html(html).passed


def assert_allowed(body):
    html = BASE.format(body=body)
    page = generate_page_direct(html)
    assert check_html(page.html).passed


# Every adjacent family behind a quoted ">", double- and
# single-quoted, mirroring the F4 investigation matrix.
QUOTED_GT_EXTERNAL = {
    "poster_dq": f'<video title="example > title" poster="{EXT}/p.jpg"></video>',
    "poster_sq": f"<video title='example > title' poster=\"{EXT}/p.jpg\"></video>",
    "poster_multi": (
        f'<video title="a > b" data-x="c > d" controls '
        f'poster="{EXT}/p.jpg"></video>'),
    "object_dq": f'<object title="a > b" data="{EXT}/x.swf"></object>',
    "object_sq": f"<object title='a > b' data=\"{EXT}/x.swf\"></object>",
    "a_ping_dq": f'<a title="a > b" href="#" ping="{EXT}/p">x</a>',
    "a_ping_sq": f"<a title='a > b' href=\"#\" ping=\"{EXT}/p\">x</a>",
    "area_ping_dq": f'<map><area title="a > b" href="#" ping="{EXT}/p"></map>',
    "area_ping_sq": f"<map><area title='a > b' href=\"#\" ping=\"{EXT}/p\"></map>",
    "body_bg_dq": f'<body title="a > b" background="{EXT}/bg.jpg">x</body>',
    "table_bg_dq": (
        f'<table title="a > b" background="{EXT}/bg.jpg">'
        "<tr><td>x</td></tr></table>"),
    "td_bg_dq": (
        f'<table><tr><td title="a > b" background="{EXT}/bg.jpg">'
        "x</td></tr></table>"),
    "th_bg_sq": (
        f"<table><tr><th title='a > b' background=\"{EXT}/bg.jpg\">"
        "x</th></tr></table>"),
    "ping_multi_url": f'<a title="a > b" href="#" ping="/local {EXT}/p">x</a>',
}


@pytest.mark.parametrize("body", QUOTED_GT_EXTERNAL.values(),
                         ids=QUOTED_GT_EXTERNAL.keys())
def test_quoted_gt_external_adjacent_refused_both_gates(body):
    assert_refused(body)


# Positive local controls with a quoted ">": local support stays.
QUOTED_GT_LOCAL = {
    "poster": '<video title="a > b" poster="./p.jpg"></video>',
    "object": '<object title="a > b" data="./x.swf"></object>',
    "a_ping": '<a title="a > b" href="#" ping="/track">x</a>',
    "background": '<body title="a > b" background="./bg.jpg">x</body>',
    "td_background": (
        '<table><tr><td title="a > b" background="./bg.jpg">'
        "x</td></tr></table>"),
}


@pytest.mark.parametrize("body", QUOTED_GT_LOCAL.values(),
                         ids=QUOTED_GT_LOCAL.keys())
def test_quoted_gt_local_adjacent_allowed_both_gates(body):
    assert_allowed(body)


def test_generic_data_and_metadata_still_not_refused():
    # Element-scoping preserved through the tokenizer scan.
    assert_allowed(f'<div title="a > b" data="{EXT}/x">y</div>')
    assert_allowed(f'<div title="a > b" metadata="{EXT}/x">y</div>')
    assert_allowed(f'<video title="a > b" data-note="{EXT}/x"></video>')


def test_authorized_tailwind_script_still_passes():
    assert_allowed(
        '<script src="https://cdn.tailwindcss.com"></script><p>x</p>')


def test_duplicate_poster_refused_either_order():
    # Browsers use the first duplicate attribute; the gates refuse
    # on any external occurrence, whichever position it is in.
    assert_refused(
        f'<video title="a > b" poster="./p.jpg" poster="{EXT}/p.jpg">'
        "</video>")
    assert_refused(
        f'<video title="a > b" poster="{EXT}/p.jpg" poster="./p.jpg">'
        "</video>")


def test_entity_encoded_poster_behind_quoted_gt_refused():
    assert_refused(
        '<video title="a > b" poster="https://exam&#112;le.com/p.jpg">'
        "</video>")
    assert_refused(
        '<video title="a > b" poster="&#104;ttps://example.com/p.jpg">'
        "</video>")


def test_double_encoded_poster_not_refused():
    # "&amp;#104;ttps:" decodes once to the literal text
    # "&#104;ttps:", a harmless relative URL to a browser. The
    # tokenizer scan must not decode a second time and refuse it.
    assert_allowed(
        '<video title="a > b" poster="&amp;#104;ttps://example.com/p.jpg">'
        "</video>")


def test_uppercase_and_unquoted_behind_quoted_gt_refused():
    assert_refused(
        f'<VIDEO TITLE="a > b" POSTER="{EXT}/p.jpg"></VIDEO>')
    assert_refused(
        f'<video title="a > b" poster={EXT}/p.jpg></video>')


def test_bare_apostrophe_in_unquoted_preceding_value():
    # title=don't is an unquoted value containing an apostrophe;
    # a quote-aware regex could misread it as opening a quoted
    # span. The tokenizer reads it the way a browser does.
    assert_refused(
        f"<video title=don't poster=\"{EXT}/p.jpg\"></video>")
    assert_allowed(
        "<video title=don't poster=\"./p.jpg\"></video>")


def test_self_closing_and_slash_separator_forms_refused():
    assert_refused(
        f'<video title="a > b" poster="{EXT}/p.jpg" /></video>')
    # Regex backstop spelling: slash between element and attribute.
    assert_refused(f'<video/poster="{EXT}/p.jpg"></video>')


def test_fake_tag_in_comment_and_textarea_safe_direction_refusal():
    # Browsers never turn these into elements, and the tokenizer
    # scan ignores them -- but the regex backstops scan the whole
    # document and refuse them anyway. That safe-direction false
    # positive predates F4 (identical on b91bac2) and is kept
    # rather than weakening the backstops in this fix.
    assert_refused(
        f'<!-- <video poster="{EXT}/p.jpg"></video> --><p>x</p>')
    assert_refused(
        f'<textarea><video poster="{EXT}/p.jpg"></video></textarea>')
