"""VektorShot adjacent resource-attribute tests — Dec 17, 2026.

Gemini finding (verified by Mewsa): <video poster>, background=,
<object data> passed both gates and actually fetched in isolated
Chromium; a/area ping passed both gates (click beacon); a
U+FEFF-prefixed https URL passed both gates (did not fetch in
Chromium — defense in depth). The fix is element-scoped with word
boundaries, so generic data= / metadata= are not refused.

No live model calls, no keys, no network in these tests.
"""

import pytest

from vektorshot import check_html, generate_page_direct

BASE = ("<!DOCTYPE html><html><head><title>t</title></head>"
        "<body>{body}</body></html>")
EXT = "https://example.com"
BOM = "\ufeff"


def assert_refused(body):
    html = BASE.format(body=body)
    with pytest.raises(ValueError):
        generate_page_direct(html)
    assert not check_html(html).passed


def assert_allowed(body):
    html = BASE.format(body=body)
    page = generate_page_direct(html)
    assert check_html(page.html).passed


EXTERNAL_ADJACENT = {
    "video_poster": f'<video poster="{EXT}/p.jpg"></video>',
    "body_background": f'<body background="{EXT}/bg.jpg"></body>',
    "table_background": f'<table background="{EXT}/bg.jpg"><tr><td>x</td></tr></table>',
    "td_background": (
        f'<table><tr><td background="{EXT}/bg.jpg">x</td></tr></table>'),
    "object_data": f'<object data="{EXT}/x.swf"></object>',
    "a_ping": f'<a href="#" ping="{EXT}/p">x</a>',
    "area_ping": f'<map><area href="#" ping="{EXT}/p"></map>',
    "a_ping_multi_url": f'<a href="#" ping="/local {EXT}/p">x</a>',
}


@pytest.mark.parametrize("body", EXTERNAL_ADJACENT.values(),
                         ids=EXTERNAL_ADJACENT.keys())
def test_external_adjacent_attrs_refused_both_gates(body):
    assert_refused(body)


LOCAL_ADJACENT = {
    "video_poster": '<video poster="./p.jpg"></video>',
    "body_background": '<body background="./bg.jpg"></body>',
    "table_background": '<table background="./bg.jpg"><tr><td>x</td></tr></table>',
    "object_data": '<object data="./x.swf"></object>',
    "a_ping": '<a href="#" ping="/track">x</a>',
}


@pytest.mark.parametrize("body", LOCAL_ADJACENT.values(),
                         ids=LOCAL_ADJACENT.keys())
def test_local_adjacent_attrs_allowed_both_gates(body):
    assert_allowed(body)


def test_generic_data_attr_not_refused():
    # Element-scoping proof: data= is only a resource URL on <object>.
    assert_allowed(f'<div data="{EXT}/x">y</div>')


def test_metadata_attr_not_refused():
    # Word-boundary proof: metadata= must not match the data rule.
    assert_allowed(f'<div metadata="{EXT}/x">y</div>')


BOM_FORMS = {
    "img_literal": f'<img src="{BOM}{EXT}/a.png">',
    "img_entity": f'<img src="&#xFEFF;{EXT}/a.png">',
    "css_url_literal": (
        f'<style>.a{{background:url("{BOM}{EXT}/a.png")}}</style>'
        "<div>x</div>"),
    "css_url_entity": (
        f'<style>.a{{background:url("&#xFEFF;{EXT}/a.png")}}</style>'
        "<div>x</div>"),
    "image_set_literal": (
        f'<style>.a{{background:image-set("{BOM}{EXT}/a.png" 1x)}}'
        "</style><div>x</div>"),
    "image_set_entity": (
        f'<style>.a{{background:image-set("&#xFEFF;{EXT}/a.png" 1x)}}'
        "</style><div>x</div>"),
}


@pytest.mark.parametrize("body", BOM_FORMS.values(), ids=BOM_FORMS.keys())
def test_bom_prefixed_url_refused_both_gates(body):
    assert_refused(body)
