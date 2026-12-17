"""HTML + Tailwind code generation for VektorShot.

Phase 1 (template path): a LayoutDescription becomes one self-contained
HTML page in the VektorFlow design system (dark theme, cyan accent).

Phase 2 (direct path): the vision model writes the HTML itself and
``generate_page_direct`` puts it through the same safety gates —
secret scan, no ``javascript:`` links, no inline event handlers, no
non-allowlisted external URLs (Tailwind CDN only), no inline
``<script>`` blocks (only the exact Tailwind CDN script tag is
allowed), and validated resource URLs in ``src``, ``href``,
``action``, ``formaction``, and ``srcset`` (quoted or unquoted),
CSS ``url()``, CSS ``@import``, string-URL image functions
(``image-set()`` and kin), and meta-refresh URLs. Attribute
values are checked after HTML character references are decoded once,
so encoded spellings such as "jav&#x61;script:" are caught; tag
names are not decoded, because browsers do not decode them either.
CSS text (style attributes and <style> blocks) is tokenized the way
a browser tokenizes it (css_syntax.py, CSS Syntax 3): escapes are
decoded once, so "url(\\6a avascript:...)" is caught as javascript:
and escape-encoded function names / keywords are recognised, and
comments are consumed between tokens, so url("https://evil"/**/)
-- which Chromium fetches -- is refused. Comment-split keywords
(u/**/rl(...), @im/**/port, url/**/(...)) fetch nothing in
Chromium because a comment separates identifiers; they are still
refused when the comment-joined target is external or unsafe, as
defense in depth, while safe local targets pass.
The template path is unchanged; the direct path is what makes a
rebuild look like the original instead of a generic sketch.

Safety rules, enforced here:
- All text from the layout is HTML-escaped.
- Images are never hotlinked: an image element becomes a styled local
  placeholder that names the asset file to supply. No external URL is
  ever written into generated code except the Tailwind CDN (allowlisted
  in verify.py).
- Any text that looks like a secret (API key, token, bearer value)
  refuses to generate: generated code must never embed credentials.
- Model-written HTML is untrusted input: anything that fails a gate
  is refused with a named reason — never silently cleaned up.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser

from .css_syntax import strip_css_comments, tokenize_css
from .models import BRAND, GeneratedPage, LayoutDescription

__all__ = ["generate_page", "generate_page_direct", "extract_html",
           "scan_direct_violations", "SECRET_PATTERNS"]

# Patterns that must never appear in generated code. The same list is
# used by verify.py; keep them in sync.
SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"sk-proj-[A-Za-z0-9_-]{8,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{10,}"),
    re.compile(r"ck_[A-Za-z0-9]{8,}"),
    re.compile(r"ghp_[A-Za-z0-9]{10,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{8,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._~+/-]{10,}"),
)

TAILWIND_CDN = "https://cdn.tailwindcss.com"


def _check_no_secrets(text, where):
    for pattern in SECRET_PATTERNS:
        if pattern.search(text or ""):
            raise ValueError(
                f"refusing to generate: text for {where} looks like a "
                "secret (API key / token). Secrets live in environment "
                "variables, never in generated code.")


def _esc(text):
    return html.escape(text or "", quote=True)


def _render_element(element):
    """One layout element -> one HTML fragment."""
    _check_no_secrets(element.text, f"element {element.kind!r}")
    text = _esc(element.text)
    if element.kind == "heading":
        return (f'<h1 class="text-4xl md:text-5xl font-bold tracking-tight '
                f'text-[{BRAND["text"]}]">{text}</h1>')
    if element.kind == "text":
        return (f'<p class="text-lg text-[{BRAND["muted"]}]">{text}</p>')
    if element.kind == "button":
        return (f'<a href="#" class="inline-block rounded-lg px-6 py-3 '
                f'font-semibold text-[#0B1220] bg-[{BRAND["accent"]}] '
                f'hover:bg-[{BRAND["accent2"]}]">{text}</a>')
    if element.kind == "nav":
        links = " ".join(
            f'<a href="#" class="hover:text-[{BRAND["accent"]}]">{_esc(w)}</a>'
            for w in (element.text or "Home").split())
        return (f'<nav class="flex items-center gap-6 text-sm '
                f'text-[{BRAND["muted"]}]">{links}</nav>')
    if element.kind == "image":
        # Local placeholder only. Never an external URL: the real asset
        # is supplied as a local file at build time.
        label = text or "image asset"
        return (f'<div class="flex items-center justify-center rounded-xl '
                f'border border-dashed border-[{BRAND["accent"]}] '
                f'bg-[{BRAND["surface"]}] px-4 py-10 text-sm '
                f'text-[{BRAND["muted"]}]" data-asset="{label}">'
                f'[ image: {label} — supply as a local file ]</div>')
    if element.kind == "input":
        return (f'<input type="text" placeholder="{text}" '
                f'class="w-full rounded-lg border border-slate-700 '
                f'bg-[{BRAND["surface"]}] px-4 py-3 '
                f'text-[{BRAND["text"]}] placeholder:text-[{BRAND["muted"]}]" />')
    if element.kind == "card":
        return (f'<section class="rounded-xl border border-slate-800 '
                f'bg-[{BRAND["surface"]}] p-6">'
                f'<p class="text-[{BRAND["text"]}]">{text}</p></section>')
    if element.kind == "footer":
        return (f'<p class="text-sm text-[{BRAND["muted"]}]">{text}</p>')
    return f'<p class="text-[{BRAND["muted"]}]">{text}</p>'


def generate_page(layout, title=None, model="stub"):
    """Render a LayoutDescription as a complete HTML page.

    Returns a GeneratedPage with cost_usd 0.0: Phase 1 generation is
    local and free. Raises ValueError on secret-looking text.
    """
    if not isinstance(layout, LayoutDescription):
        raise ValueError("layout must be a LayoutDescription")
    page_title = title or layout.page_title or "Untitled page"
    _check_no_secrets(page_title, "page title")

    header = "".join(
        _render_element(e) for e in layout.elements if e.kind == "nav")
    hero = "".join(
        _render_element(e) for e in layout.elements
        if e.kind in ("heading", "text", "button"))
    cards = "".join(
        _render_element(e) for e in layout.elements if e.kind == "card")
    rest = "".join(
        _render_element(e) for e in layout.elements
        if e.kind in ("image", "input"))
    footer = "".join(
        _render_element(e) for e in layout.elements if e.kind == "footer")

    body_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{_esc(page_title)}</title>
<script src="{TAILWIND_CDN}"></script>
<style>body {{ background: {BRAND["bg"]}; }}</style>
</head>
<body class="min-h-screen text-[{BRAND["text"]}] antialiased">
<header class="mx-auto flex max-w-5xl items-center justify-between px-6 py-5">
<span class="text-xl font-bold"><span class="text-[{BRAND["accent"]}]">V</span> VektorFlow</span>
{header}
</header>
<main class="mx-auto max-w-5xl px-6 py-10">
<div class="space-y-5">{hero}</div>
<div class="mt-10 grid gap-6 md:grid-cols-2">{cards}</div>
<div class="mt-10 space-y-6">{rest}</div>
</main>
<footer class="mx-auto max-w-5xl px-6 py-8 border-t border-slate-800">{footer}</footer>
</body>
</html>
"""
    return GeneratedPage(html=body_html, title=page_title,
                         cost_usd=0.0, model=model, rounds=0)


# --- Phase 2: model-driven generation --------------------------------

# The direct path mirrors these checks from verify.py (which imports
# scan_direct_violations from here, so the two gates stay in sync by
# construction). A model-written page is untrusted input: it goes
# through the same gates the template path enforces, and anything
# that fails is refused — never silently cleaned up.
#
# Browsers decode HTML character references in attribute values, so
# the attribute-level checks run on a decoded copy of the document:
# "jav&#x61;script:" is javascript: to a browser, and "&#32;" is a
# space. Tag names are NOT decoded by browsers, so the <script>
# checks run on the raw text: "<scr&#x69;pt>" is a bogus tag, not a
# script tag. URL values are also stripped of C0 controls and spaces
# before the scheme check (browsers drop tab/LF/CR from URLs and
# strip leading controls), so "java&Tab;script:" is caught too.
# Decoding happens exactly once: "&amp;#106;avascript:" decodes to
# the literal text "&#106;avascript:", which is a harmless relative
# URL to a browser, so it must not be refused.
_DIRECT_EVENT_ATTR = re.compile(r"""[\s"'/]on\w+\s*=""", re.IGNORECASE)
_DIRECT_TITLE = re.compile(r"<title[^>]*>.*?</title>", re.IGNORECASE | re.DOTALL)

# Script tags: only the exact Tailwind CDN script the codegen itself
# injects is authorized. Any other <script> — inline code, another
# src, code inside the tag, or a missing close tag — is a refusal.
# The patterns are case-insensitive and cover whitespace tricks
# (<ScRiPt>, <script\tsrc=...>) and unquoted attribute values.
_SCRIPT_OPEN = re.compile(r"<script\b[^>]*>", re.IGNORECASE)
_SCRIPT_CLOSE = re.compile(r"</script\s*>", re.IGNORECASE)
_SCRIPT_SRC = re.compile(
    r"""src\s*=\s*(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<bare>[^\s>]+))""",
    re.IGNORECASE)
# Resource URLs: src, href, action, formaction (quoted or unquoted)
# plus srcset (quoted or unquoted; comma-separated "url [descriptor]"
# candidates).
_RESOURCE_URL_ATTRS = re.compile(
    r"""(?P<attr>src|href|action|formaction)\s*=\s*"""
    r"""(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<bare>[^\s>]+))""",
    re.IGNORECASE)
_SRCSET_ATTR = re.compile(
    r"""srcset\s*=\s*(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<bare>[^\s>]+))""",
    re.IGNORECASE)
# Adjacent resource attributes (Gemini finding, Dec 17, 2026):
# <video poster>, background= on body/table/td/th, <object data>,
# and ping= on a/area all fetch (poster/background/object verified
# fetching in isolated Chromium; ping is a click beacon). Each
# pattern is element-scoped with a word boundary before the
# attribute name, so a generic data= or metadata= on other elements
# is NOT refused by this rule. These regexes are backstops only:
# their [^>]*? element bridge cannot cross a ">" inside a quoted
# attribute value (Big Chat Finding F4, Dec 17, 2026 -- a quoted
# title="a > b" before poster= blinded them while Chromium still
# fetched), so _scan_adjacent_attrs_html below re-checks the same
# attributes with a real HTML tokenizer.
_ATTR_VALUE = r"""(?:\"(?P<dq>[^\"]*)\"|'(?P<sq>[^']*)'|(?P<bare>[^\s>]+))"""
_VIDEO_POSTER_ATTR = re.compile(
    r"<video\b[^>]*?(?<![\w-])poster\s*=\s*" + _ATTR_VALUE,
    re.IGNORECASE)
_BACKGROUND_ATTR = re.compile(
    r"<(?:body|table|td|th)\b[^>]*?(?<![\w-])background\s*=\s*"
    + _ATTR_VALUE, re.IGNORECASE)
_OBJECT_DATA_ATTR = re.compile(
    r"<object\b[^>]*?(?<![\w-])data\s*=\s*" + _ATTR_VALUE,
    re.IGNORECASE)
_PING_ATTR = re.compile(
    r"<(?:a|area)\b[^>]*?(?<![\w-])ping\s*=\s*" + _ATTR_VALUE,
    re.IGNORECASE)

# CSS url(...) in style attributes and <style> blocks: quoted,
# single-quoted, or unquoted. The unquoted form stops at the first
# ")", so "url(javascript:alert(1))" captures "javascript:alert(1"
# — still enough for the scheme check to refuse it. Comments may
# sit between tokens (url("x"/**/) fetches in Chromium and slipped
# past the follow-up-3 pattern, which demanded ")" right after
# optional whitespace); the token scan below is the primary check
# and this regex is kept as a backstop.
_CSS_COMMENT = r"/\*.*?\*/"
_CSS_URL = re.compile(
    r"""url\s*\(\s*(?:""" + _CSS_COMMENT + r"""\s*)*"""
    r"""(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<bare>[^)]*?))"""
    r"""(?:\s|""" + _CSS_COMMENT + r""")*\)""",
    re.IGNORECASE | re.DOTALL)

# CSS @import: url(...) form, or a bare quoted string, with optional
# whitespace or /* comments */ between the keyword and the URL and
# optional layer / supports() / media queries after it (ignored).
# The url(...) alternative is tried first so the string inside it is
# not also matched as a bare-string import. "@import" with no URL
# is invalid CSS and is ignored by browsers, so it is ignored here.
_CSS_IMPORT = re.compile(
    r"""@import(?:\s|/\*.*?\*/)*"""
    r"""(?:url\s*\(\s*(?:/\*.*?\*/\s*)*"""
    r"""(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<bare>[^)]*?))"""
    r"""(?:\s|/\*.*?\*/)*\)"""
    r"""|"(?P<dq2>[^"]*)"|'(?P<sq2>[^']*)')""",
    re.IGNORECASE | re.DOTALL)

# CSS functions whose argument can be a bare string URL, no url()
# needed: image-set() / -webkit-image-set() fetch the string in
# Chromium (verified against a local probe server, Dec 17, 2026;
# see verification/css-image-set/). cross-fade() /
# -webkit-cross-fade(), image(), element(), and the @font-face
# src() function fetched nothing as bare strings in Chromium, but
# their string argument is a URL in the specs (CSS Images 3/4,
# CSS Fonts 4), so external/unsafe strings in them are refused as
# defense in depth, the same policy as comment-split keywords.
# Safe local strings pass. paint() / attr() take no URL string
# and are not scanned.
_CSS_STRING_URL_FUNCTIONS = frozenset({
    "image-set", "-webkit-image-set",
    "cross-fade", "-webkit-cross-fade",
    "image", "element", "src",
})

# Regex backstop for the same functions (malformed style
# attributes and whole-document scan, mirroring _CSS_URL): the
# first quoted string inside the parentheses. The token scan is
# primary and sees every string argument at any nesting depth.
_CSS_STRING_URL_FN = re.compile(
    r"""(?<![\w-])(?P<fn>image-set|-webkit-image-set|cross-fade"""
    r"""|-webkit-cross-fade|image|element|src)\s*\([^)]*?"""
    r"""(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)')""",
    re.IGNORECASE | re.DOTALL)

# CSS text lives in style attributes (quoted or unquoted) and in
# <style> blocks. The block body runs to the first </style> or to
# the end of the document (an unclosed <style> swallows the rest).
_STYLE_ATTR = re.compile(
    r"""(?<![\w-])style\s*=\s*"""
    r"""(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<bare>[^\s>]+))""",
    re.IGNORECASE)
_STYLE_BLOCK = re.compile(
    r"<style\b[^>]*>(?P<body>.*?)(?:</style\s*>|$)",
    re.IGNORECASE | re.DOTALL)

_HEX_DIGITS = set("0123456789abcdefABCDEF")
_CSS_WS = " \t\n\r\f"


def _css_unescape(text: str) -> str:
    """Decode CSS escape sequences the way browsers do (CSS Syntax
    Module Level 3, section 4.3.7, "consume an escaped code point").

    Decodes exactly once, left to right — a decoded backslash never
    starts a second escape, matching the browser's single tokenizing
    pass ("\\5c 6a..." decodes to the literal text "\\6a...", not
    to "j"):
    - backslash + 1-6 hex digits + one optional whitespace (the
      terminator, CRLF counting as one) -> that code point;
      NUL, surrogates, and values above U+10FFFF become U+FFFD.
    - backslash + newline (LF, CR, FF, or CRLF) -> nothing: a line
      continuation, escape and newline both dropped.
    - backslash + any other character -> that character literally
      ("\\j" is "j", "\\:" is ":", "\\/" is "/").
    - a trailing lone backslash -> U+FFFD.
    """
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        if i + 1 >= n:
            out.append("\ufffd")
            i += 1
            continue
        nxt = text[i + 1]
        if nxt in "\n\r\f":
            # Line continuation: escape + newline are dropped.
            i += 2
            if nxt == "\r" and i < n and text[i] == "\n":
                i += 1
            continue
        if nxt in _HEX_DIGITS:
            j = i + 1
            digits = ""
            while j < n and len(digits) < 6 and text[j] in _HEX_DIGITS:
                digits += text[j]
                j += 1
            # One optional whitespace terminator (CRLF counts as one).
            if j < n and text[j] in _CSS_WS:
                if text[j] == "\r" and j + 1 < n and text[j + 1] == "\n":
                    j += 2
                else:
                    j += 1
            value = int(digits, 16)
            if value == 0 or value > 0x10FFFF or 0xD800 <= value <= 0xDFFF:
                out.append("\ufffd")
            else:
                out.append(chr(value))
            i = j
            continue
        # Backslash + any other character: that character literally.
        out.append(nxt)
        i += 2
    return "".join(out)


def _css_segments(decoded: str):
    """The CSS text of a document: style attribute values and
    <style> block bodies. Only CSS is parsed as CSS — the
    escape-normalized url() and @import checks run on these
    segments. (A separate whole-document url() backstop in
    scan_direct_violations keeps the follow-up-2 refusal of a
    "url(...)" in visible text or a malformed attribute; see there.)
    """
    for match in _STYLE_ATTR.finditer(decoded):
        yield _attr_value(match)
    for match in _STYLE_BLOCK.finditer(decoded):
        yield match.group("body")

# <meta http-equiv="refresh" content="0;url=...">: http-equiv and
# content may each be quoted or unquoted; the url inside content may
# be quoted or bare.
_META_TAG = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_HTTP_EQUIV_ATTR = re.compile(
    r"""http-equiv\s*=\s*(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<bare>[^\s>]+))""",
    re.IGNORECASE)
_META_CONTENT_ATTR = re.compile(
    r"""content\s*=\s*(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<bare>[^\s>]+))""",
    re.IGNORECASE)
_META_REFRESH_URL = re.compile(
    r"""url\s*=\s*(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<bare>[^;]*))""",
    re.IGNORECASE)

# Quoted / bare attribute values, used to blank values out of the
# handler view (below): a handler name must be found in tag markup,
# never inside a value such as href=".../onload=1" or a title that
# merely mentions "onload=".
_DQ_VALUE = re.compile(r'"[^"]*"')
_SQ_VALUE = re.compile(r"'[^']*'")
_BARE_VALUE = re.compile(r"=\s*[^\"'\s>]+")
# U+FEFF included: a BOM-prefixed URL passed both gates before
# (Gemini finding, Dec 17, 2026). It did not fetch in Chromium, so
# this is defense in depth; stripping it exposes the real scheme.
_URL_CONTROLS = re.compile(r"[\x00-\x20\ufeff]")


def _attr_value(match):
    """The attribute value from a quoted-or-unquoted regex match.

    All attribute regexes below use the same named groups (dq / sq /
    bare), so this works for script src, resource URLs, and srcset.
    The @import pattern adds dq2 / sq2 for its bare-string form.
    """
    for group in ("dq", "sq", "bare", "dq2", "sq2"):
        value = match.group(group)
        if value is not None:
            return value
    return ""


# A URL scheme, per WHATWG URL syntax: ALPHA *( ALPHA / DIGIT / "+" /
# "-" / "." ) followed by ":". Anything matching this is an absolute
# URL with that scheme, however the slashes after it are spelled.
_URL_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")

# Schemes whose URLs name a network/file resource. Refused as
# external assets in every spelling Chromium canonicalizes to them.
_EXTERNAL_SCHEMES = frozenset(
    ("http", "https", "ws", "wss", "ftp", "file"))


def _check_resource_url(attr, url, violations):
    """One resource URL against the gates. Appends (code, message).

    The URL arrives already entity-decoded (attribute checks run on
    the decoded copy). C0 controls and spaces are stripped before
    the scheme check, matching how browsers treat them in URLs
    (tab/LF/CR are dropped; leading controls/spaces are stripped).

    Canonicalization (Dec 17, 2026, Big Chat finding): Chromium's
    WHATWG URL parser lowercases the scheme, treats a backslash as
    a slash for special schemes, and tolerates a missing, single,
    or mixed slash run after the scheme -- "http:/host/x",
    "http:host/x", the backslash spellings and "HTTP://host/x" all
    fetch http://host/x (verified against an isolated localhost
    probe server; see verification/url-canonicalization/). The
    decision therefore never depends on the slash spelling: any
    URL with a scheme is refused, except the one exact allowlisted
    Tailwind CDN URL. That is deny-by-default for schemes --
    mailto:, tel:, blob:, about: and kin are refused too (no
    existing test or generated page needs them; a screenshot
    rebuild has no business emitting them). Scheme-relative URLs
    are refused when the first two characters are any mix of slash
    and backslash, matching what Chromium fetches under an
    http(s) base. What remains -- no scheme, not scheme-relative
    -- is a local reference ("local.png", "./", "../",
    "/local.png", "#fragment", "?query", a colon later in the
    path/query/fragment) and passes.
    """
    url = _URL_CONTROLS.sub("", (url or "").strip())
    lowered = url.lower()
    if lowered.startswith(("javascript:", "vbscript:")):
        if attr == "href":
            violations.append(("javascript-href",
                               "javascript: link found in generated page"))
        else:
            violations.append(("unsafe-url-scheme",
                               f"unsafe URL scheme in {attr}: "
                               f"{url}"))
        return
    if lowered.startswith("data:"):
        violations.append(("unsafe-url-scheme",
                           f"unsafe URL scheme in {attr}: {url}"))
        return
    scheme_match = _URL_SCHEME.match(url)
    if scheme_match:
        scheme = scheme_match.group(1).lower()
        if scheme in _EXTERNAL_SCHEMES:
            violations.append(("external-asset",
                               "external URL is not allowlisted: "
                               f"{url} — assets must be local files, "
                               "never hotlinks"))
        else:
            violations.append(("unsafe-url-scheme",
                               f"unsafe URL scheme in {attr}: {url}"))
        return
    if len(url) >= 2 and url[0] in "/\\" and url[1] in "/\\":
        violations.append(("external-asset",
                           "external URL is not allowlisted: "
                           f"{url} — assets must be local files, "
                           "never hotlinks"))


# Adjacent attributes by element, for the HTML-tokenizer scan.
# The label is what _check_resource_url reports; "object data"
# matches the regex backstop's label so identical findings dedupe.
_ADJACENT_ATTRS = {
    "video": ("poster", "poster"),
    "object": ("data", "object data"),
    "body": ("background", "background"),
    "table": ("background", "background"),
    "td": ("background", "background"),
    "th": ("background", "background"),
    "a": ("ping", "ping"),
    "area": ("ping", "ping"),
}

# Elements whose content a browser treats as text, not markup:
# a "<video poster=...>" inside <textarea>/<title> (RCDATA) or
# after <plaintext> never becomes an element and never fetches,
# so the tokenizer scan ignores start tags inside them.
# (HTMLParser already treats <script>/<style> content as CDATA.)
_TEXT_CONTENT_ELEMENTS = frozenset(("textarea", "title", "plaintext"))


class _AdjacentAttrParser(HTMLParser):
    """Collect adjacent resource attributes the way a browser
    tokenizes tags: a ">" inside a quoted attribute value is data,
    not the end of the tag (Finding F4). Duplicate attributes are
    all reported and all checked -- browsers use the first, but
    refusing on any external occurrence is the safe direction."""

    def __init__(self, violations):
        super().__init__(convert_charrefs=False)
        self._violations = violations
        self._text_element = None

    def handle_starttag(self, tag, attrs):
        if self._text_element is not None:
            return
        if tag in _TEXT_CONTENT_ELEMENTS:
            self._text_element = tag
            return
        wanted = _ADJACENT_ATTRS.get(tag)
        if wanted is None:
            return
        attr_name, label = wanted
        for name, value in attrs:
            if name != attr_name or value is None:
                continue
            if attr_name == "ping":
                # ping takes a space-separated list of URLs.
                for candidate in value.split():
                    _check_resource_url(label, candidate,
                                        self._violations)
            else:
                _check_resource_url(label, value, self._violations)

    def handle_endtag(self, tag):
        if tag == self._text_element and tag != "plaintext":
            self._text_element = None


def _scan_adjacent_attrs_html(decoded, violations):
    """HTML-tokenizer scan of the adjacent resource attributes.

    Runs on the already entity-decoded document, like every other
    attribute check. HTMLParser also unescapes attribute values,
    which would decode a second time ("&amp;#104;ttps:" arrived
    here as "&#104;ttps:" and must stay a harmless literal, not
    become "https:"), so "&" is re-escaped before feeding: the
    parser's unescape then restores exactly the decoded values,
    one decode total, matching the browser. A parser failure is
    a violation, never a silent pass.
    """
    parser = _AdjacentAttrParser(violations)
    try:
        parser.feed(decoded.replace("&", "&amp;"))
        parser.close()
    except Exception:
        violations.append(("unparseable-html",
                           "generated page could not be parsed as "
                           "HTML — refusing rather than guessing"))


def _scan_css_tokens(css_text, violations):
    """Token-level CSS scan (css_syntax.tokenize_css, CSS Syntax 3).

    This is the primary CSS check: it sees what a browser's
    tokenizer sees. A url token's value, the string argument of a
    url( function token, every string argument of a string-URL
    image function (image-set() and kin -- Chromium fetches
    image-set("https://evil/x.png" 1x) with no url() anywhere),
    and the string / url / url( argument of an
    @import at-keyword are checked as resource URLs. Comments
    produce no token, so url("https://evil"/**/) is function +
    string + ")" here and is refused (Chromium fetches it; the
    follow-up-3 regex accepted it). Comment-split keywords --
    u/**/rl(...), @im/**/port, url/**/(...) -- tokenize as separate
    identifiers and fetch nothing in Chromium (verified against a
    local probe server, Dec 17, 2026); the joined-comment scan in
    scan_direct_violations refuses their external/unsafe forms as
    defense in depth. Bad-url token values are checked too: a
    browser fetches nothing for them, but "url(javascript:alert(1))"
    is a bad-url token and refusing it is the safe direction the
    earlier gates already took.
    """
    tokens = [t for t in tokenize_css(css_text)
              if t.kind != "whitespace"]
    for idx, token in enumerate(tokens):
        if token.kind in ("url", "bad-url"):
            _check_resource_url("css url()", token.value, violations)
        elif token.kind == "function" and token.value.lower() == "url":
            if idx + 1 < len(tokens) and tokens[idx + 1].kind == "string":
                _check_resource_url("css url()", tokens[idx + 1].value,
                                    violations)
        elif (token.kind == "function"
              and token.value.lower() in _CSS_STRING_URL_FUNCTIONS):
            # image-set("https://evil/x.png" 1x) fetches with no
            # url() anywhere. Every string argument inside the
            # parentheses, at any nesting depth, is checked as a
            # resource URL: image-set candidates beyond the first
            # (a 2x candidate fetches on other displays), nested
            # image-set() inside cross-fade(), and so on. A string
            # right after a nested url( is already checked as a
            # css url() above, so it is not reported twice. Local
            # strings -- image-set("local.png" 1x),
            # type("image/png") -- pass.
            name = token.value.lower()
            depth = 1
            prev = token
            for inner in tokens[idx + 1:]:
                if inner.kind in ("function", "("):
                    depth += 1
                elif inner.kind == ")":
                    depth -= 1
                    if depth == 0:
                        break
                elif inner.kind == "string" and not (
                        prev.kind == "function"
                        and prev.value.lower() == "url"):
                    _check_resource_url(f"css {name}()", inner.value,
                                        violations)
                prev = inner
        elif (token.kind == "at-keyword"
              and token.value.lower() == "import"):
            if idx + 1 >= len(tokens):
                continue
            nxt = tokens[idx + 1]
            if nxt.kind == "string":
                _check_resource_url("css @import", nxt.value, violations)
            elif nxt.kind in ("url", "bad-url"):
                _check_resource_url("css @import", nxt.value, violations)
            elif (nxt.kind == "function" and nxt.value.lower() == "url"
                  and idx + 2 < len(tokens)
                  and tokens[idx + 2].kind == "string"):
                _check_resource_url("css @import",
                                    tokens[idx + 2].value, violations)


def _handler_view(decoded: str) -> str:
    """The decoded document with attribute values blanked out.

    A handler attribute (onerror, onload, ...) is a name in tag
    markup; the text inside a value can never be one. Blanking values
    keeps the check from firing on a URL or title that merely
    mentions one ("pages/onload=1.html", title="click onload=now").
    Quoted values collapse to empty quotes so the quote that
    separated them from the next attribute stays a separator:
    src="x"onerror=... still reads as `"onerror=` after blanking.
    Bare values are blanked only when they start with a non-quote
    character, so the empty quotes left by the first pass are kept.
    """
    view = _DQ_VALUE.sub('""', decoded)
    view = _SQ_VALUE.sub("''", view)
    view = _BARE_VALUE.sub("=", view)
    return view


def scan_direct_violations(html_doc: str) -> list:
    """Static safety scan shared by generate_page_direct and check_html.

    Returns a list of (code, message) for every violation found; an
    empty list means the HTML passed the static gates. Covers inline
    <script> blocks (only the exact Tailwind CDN script tag is
    allowed), inline event handlers (on* attributes — the separator
    before one may be whitespace, a quote, or a slash, and may itself
    be entity-encoded), unsafe URL schemes (javascript:, vbscript:,
    data:, including entity-encoded or control-character-padded
    spellings), and non-allowlisted external URLs in src, href,
    action, formaction, srcset (quoted or unquoted), CSS url() and
    CSS @import (quoted, unquoted, and bare-string forms, with
    layer / supports() / media queries ignored), and meta-refresh
    URLs. CSS text is escape-decoded once before checking, so
    escape-encoded schemes ("\\6a avascript:"), escape-encoded
    function names ("u\\72l(...)"), and escape-encoded keywords
    ("@\\69mport") are caught. The scan never cleans anything:
    callers refuse on any violation, with the named reason.
    """
    violations = []
    text = html_doc or ""
    # Tag names are not decoded by browsers, so the <script> checks
    # run on the raw text.
    for open_match in _SCRIPT_OPEN.finditer(text):
        tag = open_match.group(0)
        src_match = _SCRIPT_SRC.search(tag)
        src = _attr_value(src_match) if src_match else None
        if src is None:
            violations.append(("inline-script",
                               "inline <script> block found — generated "
                               "pages must not run inline scripts"))
            continue
        if src != TAILWIND_CDN:
            violations.append(("unauthorized-script-src",
                               "script source is not allowlisted: "
                               f"{src} — only the Tailwind CDN script "
                               "is allowed"))
            continue
        # Authorized src: the tag must be empty and closed. Code
        # inside it, or a missing close tag, is still a refusal —
        # an unclosed <script> would swallow the rest of the page.
        close_match = _SCRIPT_CLOSE.search(text, open_match.end())
        if close_match is None:
            violations.append(("inline-script",
                               "unclosed <script> tag found — generated "
                               "pages must not run inline scripts"))
            continue
        if text[open_match.end():close_match.start()].strip():
            violations.append(("inline-script",
                               "inline code inside <script> tag found — "
                               "generated pages must not run inline "
                               "scripts"))
    # Everything below is an attribute value, which browsers decode:
    # run it on the entity-decoded copy.
    decoded = html.unescape(text)
    # --- inline event handlers ---
    if _DIRECT_EVENT_ATTR.search(_handler_view(decoded)):
        violations.append(("inline-handler",
                           "inline event handler (onclick etc.) found — "
                           "generated pages must not run inline scripts"))
    # --- resource URLs ---
    # Finding F3: the exact Tailwind CDN URL is authorized only as the
    # sole src attribute of a validated, empty, closed <script> tag —
    # never in href, <img src>, srcset, CSS url(), image-set(),
    # @import, inline style, or meta refresh.
    authorized_script_src_spans = set()
    escaped_cdn = re.escape(TAILWIND_CDN)
    exact_tailwind_open = re.compile(
        rf'<script\s+src\s*=\s*(?:"{escaped_cdn}"|\x27{escaped_cdn}\x27|{escaped_cdn})\s*>',
        re.IGNORECASE)
    for open_match in _SCRIPT_OPEN.finditer(decoded):
        tag = open_match.group(0)
        if not exact_tailwind_open.fullmatch(tag):
            continue
        close_match = _SCRIPT_CLOSE.search(decoded, open_match.end())
        if close_match is None:
            continue
        if decoded[open_match.end():close_match.start()].strip():
            continue
        src_match = _SCRIPT_SRC.search(tag)
        if src_match:
            authorized_script_src_spans.add(
                (open_match.start() + src_match.start(),
                 open_match.start() + src_match.end()))
    for match in _RESOURCE_URL_ATTRS.finditer(decoded):
        if (match.group("attr").lower() == "src"
                and _attr_value(match) == TAILWIND_CDN
                and (match.start(), match.end()) in authorized_script_src_spans):
            continue
        _check_resource_url(match.group("attr").lower(),
                            _attr_value(match), violations)
    for match in _SRCSET_ATTR.finditer(decoded):
        for candidate in _attr_value(match).split(","):
            parts = candidate.strip().split()
            if parts:
                _check_resource_url("srcset", parts[0], violations)
    # --- adjacent resource attributes (element-scoped) ---
    for pattern, attr in ((_VIDEO_POSTER_ATTR, "poster"),
                          (_BACKGROUND_ATTR, "background"),
                          (_OBJECT_DATA_ATTR, "object data")):
        for match in pattern.finditer(decoded):
            _check_resource_url(attr, _attr_value(match), violations)
    for match in _PING_ATTR.finditer(decoded):
        # ping takes a space-separated list of URLs.
        for candidate in _attr_value(match).split():
            _check_resource_url("ping", candidate, violations)
    # Finding F4: the regex bridges above stop at a quoted ">", so
    # re-check the same attributes with an HTML tokenizer. The
    # regexes stay as backstops for spellings the tokenizer reads
    # differently (e.g. <video/poster=...>); identical findings
    # dedupe at the end of this function.
    _scan_adjacent_attrs_html(decoded, violations)
    # --- CSS url() and @import in style attributes and <style> blocks ---
    # CSS text is escape-decoded first: browsers decode CSS escapes
    # while tokenizing CSS, so "url(\\6a avascript:...)" is
    # javascript: to a browser, "u\\72l(...)" is url(), and
    # "@\\69mport" is @import. Decoding happens once, left to right,
    # and only inside real CSS (style attributes and <style> blocks):
    # a backslash in an HTML attribute URL is literal there, not a
    # CSS escape, so resource URLs and meta-refresh URLs are NOT
    # CSS-decoded.
    for css_text in _css_segments(decoded):
        # Primary: tokenize as a browser does (comments consumed,
        # escapes decoded once by the tokenizer itself -- do not
        # pre-unescape, that would decode string escapes twice).
        _scan_css_tokens(css_text, violations)
        # Defense in depth: also scan with comments removed and
        # the halves joined. Chromium does not fetch the
        # comment-split forms u/**/rl(...), @im/**/port, or
        # url/**/(...) -- a comment separates identifiers -- but
        # refusing them when the joined target is external or
        # unsafe costs nothing: safe local targets still pass, and
        # no other CSS parser or future browser change can turn
        # the split spelling into a fetch past these gates. Both
        # orders are scanned so escape+comment combinations
        # ("u/**/r\\6c(...)", "\\75/**/rl(...)") join up too.
        joined = strip_css_comments(css_text)
        _scan_css_tokens(joined, violations)
        for normalized in (_css_unescape(css_text),
                           _css_unescape(joined),
                           strip_css_comments(_css_unescape(css_text))):
            for match in _CSS_URL.finditer(normalized):
                _check_resource_url("css url()", _attr_value(match),
                                    violations)
            for match in _CSS_IMPORT.finditer(normalized):
                _check_resource_url("css @import", _attr_value(match),
                                    violations)
            for match in _CSS_STRING_URL_FN.finditer(normalized):
                _check_resource_url(
                    f"css {match.group('fn').lower()}()",
                    _attr_value(match), violations)
    # Backstop: the whole-document url() scan from follow-up 2, run
    # on both the decoded text and the CSS-normalized text, for both
    # url() and @import. Segment extraction follows HTML attribute
    # quoting, so a style attribute whose value itself contains a
    # quote — <div style="background:url("javascript:alert(1)")">
    # — ends at the inner quote and the segment only holds
    # "background:url(". Browsers parse that as a truncated
    # attribute (no fetch), but the follow-up-2 tests refuse the raw
    # text, and the backstop keeps that refusal — including when
    # the scheme inside the quotes is escape-encoded. The
    # normalized pass can also refuse a "url(...)" or "@import" in
    # visible text, a comment, or a non-style attribute — a
    # safe-direction false positive inherited from follow-up 2.
    for haystack in (decoded, _css_unescape(decoded),
                     _css_unescape(strip_css_comments(decoded)),
                     strip_css_comments(_css_unescape(decoded))):
        for match in _CSS_URL.finditer(haystack):
            _check_resource_url("css url()", _attr_value(match),
                                violations)
        for match in _CSS_IMPORT.finditer(haystack):
            _check_resource_url("css @import", _attr_value(match),
                                violations)
        for match in _CSS_STRING_URL_FN.finditer(haystack):
            _check_resource_url(
                f"css {match.group('fn').lower()}()",
                _attr_value(match), violations)
    # --- <meta http-equiv="refresh" content="0;url=..."> ---
    for tag_match in _META_TAG.finditer(decoded):
        tag = tag_match.group(0)
        equiv_match = _HTTP_EQUIV_ATTR.search(tag)
        if equiv_match is None:
            continue
        if _attr_value(equiv_match).strip().lower() != "refresh":
            continue
        content_match = _META_CONTENT_ATTR.search(tag)
        if content_match is None:
            continue
        url_match = _META_REFRESH_URL.search(
            _attr_value(content_match))
        if url_match is None:
            continue
        _check_resource_url("meta refresh", _attr_value(url_match),
                            violations)
    # Identical findings from the segment scan and the backstop are
    # one finding, not two: drop exact (code, message) duplicates,
    # keeping first-occurrence order.
    seen = set()
    unique = []
    for code, message in violations:
        if (code, message) not in seen:
            seen.add((code, message))
            unique.append((code, message))
    # The token scan and the regex backstop can report the same URL
    # truncated differently ("javascript:alert" from a bad-url
    # token vs "javascript:alert(1" from the regex): keep only the
    # longest message per code when one is a prefix of another.
    return [(code, message) for code, message in unique
            if not any(other_code == code and other != message
                       and other.startswith(message)
                       for other_code, other in unique)]


def _check_direct_html(html_doc: str) -> None:
    """Safety gates for model-written HTML. Raises ValueError on violation."""
    _check_no_secrets(html_doc, "model-written page")
    for _code, message in scan_direct_violations(html_doc):
        raise ValueError(f"refusing model-written page: {message}")


def extract_html(model_reply: str) -> str:
    """Pull the HTML document out of a model's raw reply.

    Strips markdown fences and surrounding prose, keeps the slice from
    the first ``<!DOCTYPE html>`` (or ``<html``) to the last
    ``</html>``. A missing doctype is added; a reply with no ``<html``
    tag at all raises ValueError — there is nothing to build from.
    """
    if not isinstance(model_reply, str) or not model_reply.strip():
        raise ValueError("model reply is empty: no HTML to extract")
    text = model_reply
    lines = [line for line in text.splitlines()
             if not line.strip().startswith("```")]
    text = "\n".join(lines)
    lowered = text.lower()
    start = lowered.find("<!doctype html")
    if start < 0:
        start = lowered.find("<html")
    if start < 0:
        raise ValueError(
            "model reply contained no HTML document "
            "(no <html> tag found) — re-prompt the model, do not guess "
            "a page.")
    end = lowered.rfind("</html>")
    if end < 0:
        raise ValueError(
            "model reply has an opening <html> tag but no closing "
            "</html> — the reply looks truncated; re-prompt the model.")
    html_doc = text[start:end + len("</html>")].strip()
    if not html_doc.lower().startswith("<!doctype html"):
        html_doc = "<!DOCTYPE html>\n" + html_doc
    return html_doc


def generate_page_direct(model_reply: str, title: str | None = None,
                         model: str = "gemini-4-hydrogen") -> GeneratedPage:
    """Build a page from the model's own HTML reply.

    Extracts the document, runs the safety gates (secret scan, no
    inline <script> blocks, only the Tailwind CDN script source, no
    ``javascript:`` links, no inline handlers, no non-allowlisted
    external URLs in src/href/action/formaction/srcset, CSS url(),
    or meta-refresh URLs — with entity-encoded and control-padded
    spellings decoded before checking), injects the
    Tailwind CDN script and a ``<title>`` when the model left them
    out, then runs the gates again on the final output so only the
    exact injected Tailwind tag survives. Returns a GeneratedPage.
    The result is still untrusted until ``check_html`` passes AND a
    live render proves it — this function only proves the gates passed.
    """
    html_doc = extract_html(model_reply)
    _check_direct_html(html_doc)
    if TAILWIND_CDN not in html_doc:
        script = f'<script src="{TAILWIND_CDN}"></script>'
        lowered = html_doc.lower()
        head_end = lowered.find("</head>")
        if head_end >= 0:
            html_doc = (html_doc[:head_end] + script + "\n"
                        + html_doc[head_end:])
        else:
            html_doc = script + "\n" + html_doc
    page_title = title or "VektorShot page"
    if not _DIRECT_TITLE.search(html_doc):
        title_tag = f"<title>{_esc(page_title)}</title>"
        lowered = html_doc.lower()
        head_start = lowered.find("<head")
        if head_start >= 0:
            head_close = html_doc.find(">", head_start)
            html_doc = (html_doc[:head_close + 1] + "\n" + title_tag
                        + html_doc[head_close + 1:])
        else:
            html_doc = title_tag + "\n" + html_doc
    else:
        match = _DIRECT_TITLE.search(html_doc)
        inner = re.sub(r"<[^>]+>", "", match.group(0)).strip()
        if inner:
            page_title = inner
    # Final-output check: the gates run again after injection so the
    # delivered page holds only the exact injected Tailwind tag.
    _check_direct_html(html_doc)
    return GeneratedPage(html=html_doc, title=page_title,
                         cost_usd=0.0, model=model, rounds=0)
