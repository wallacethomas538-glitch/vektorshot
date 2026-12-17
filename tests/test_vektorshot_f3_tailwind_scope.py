"""VektorShot Finding F3 tests — Tailwind CDN allowlist scope.

Gemini-designed, Mewsa-recreated since her file content was not
supplied (Dec 17, 2026). Big Chat Finding F3: the exact Tailwind CDN
URL was accepted by the shared scanner in any attribute/context, not
only as the authorized Tailwind script element. The fix removes the
blanket exemption from _check_resource_url() and exempts only the
exact src attribute span of a validated, empty, closed
<script src="https://cdn.tailwindcss.com"></script> element.

No live model calls, no keys, no network in these tests.
"""

import pytest

from vektorshot import check_html, generate_page_direct

CDN = "https://cdn.tailwindcss.com"
BASE = ("<!DOCTYPE html><html><head><title>t</title></head>"
        "<body>{body}</body></html>")


def assert_refused(body):
    """Both gates must refuse the same unsafe HTML."""
    html = BASE.format(body=body)
    with pytest.raises(ValueError):
        generate_page_direct(html)
    assert not check_html(html).passed


def assert_allowed(body):
    """Both gates must accept the same safe HTML."""
    html = BASE.format(body=body)
    page = generate_page_direct(html)
    assert check_html(page.html).passed


UNAUTHORIZED_CDN_CONTEXTS = {
    "a_href": f'<a href="{CDN}">Open</a>',
    "img_src": f'<img src="{CDN}">',
    "srcset": f'<img srcset="{CDN} 1x">',
    "css_url_quoted": f'<style>.a{{background:url("{CDN}")}}</style><div>x</div>',
    "css_url_unquoted": f"<style>.a{{background:url({CDN})}}</style><div>x</div>",
    "image_set": f'<style>.a{{background:image-set("{CDN}" 1x)}}</style><div>x</div>',
    "webkit_image_set": (
        f'<style>.a{{background:-webkit-image-set("{CDN}" 1x)}}</style>'
        "<div>x</div>"),
    "at_import_string": f'<style>@import "{CDN}";</style><div>x</div>',
    "at_import_url": f'<style>@import url("{CDN}");</style><div>x</div>',
    "inline_style_url": f'<div style="background:url({CDN})">x</div>',
    "inline_style_image_set": (
        f"<div style=\"background:image-set('{CDN}' 1x)\">x</div>"),
    "script_plus_bad_img": (
        f'<script src="{CDN}"></script><img src="{CDN}">'),
}


@pytest.mark.parametrize("body", UNAUTHORIZED_CDN_CONTEXTS.values(),
                         ids=UNAUTHORIZED_CDN_CONTEXTS.keys())
def test_exact_cdn_refused_outside_authorized_script(body):
    assert_refused(body)


def test_authorized_tailwind_script_passes_both_gates():
    assert_allowed(f'<script src="{CDN}"></script><div>x</div>')


def test_tailwind_script_with_extra_attribute_refused():
    assert_refused(
        f'<script src="{CDN}" data-extra="1"></script><div>x</div>')


def test_tailwind_script_with_duplicate_src_refused():
    assert_refused(
        f'<script src="{CDN}" src="{CDN}"></script><div>x</div>')
