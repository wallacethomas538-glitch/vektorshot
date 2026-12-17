"""A small CSS Syntax Module Level 3 tokenizer (stdlib only).

Why this exists: the safety gates used to find CSS ``url()`` and
``@import`` with regular expressions. Big Chat's Dec 17, 2026 review
(HOLD / FIX FIRST) asked whether comment tokenization could split a
keyword past the regexes -- ``u/**/rl(...)``, ``@im/**/port ...``,
``url/**/(...)`` -- and whether regex scanning should be replaced
with standards-compliant parsing. This module is that parser: a
tokenizer following CSS Syntax 3 section 4 ("Tokenization"), scoped
to what the gates need. It is not a full stylesheet parser and does
not validate declarations; it produces the token stream a browser
sees, so the gates can inspect url tokens, ``url(`` function tokens,
string tokens, and at-keywords exactly as tokenized.

Browser facts this encodes (verified in headless Chromium against a
local probe server, Dec 17, 2026; see
verification/css-comment-tokenization/):

- A comment is consumed and produces no token, and it separates
  identifiers: ``u/**/rl(x)`` is ident ``u`` + ident ``rl`` + a
  parenthesized block, NOT a url. ``@im/**/port`` is at-keyword
  ``im``, not ``import``. ``url/**/(x)`` is ident ``url`` + block,
  not a function. Chromium fetched none of these.
- Comments ARE invisible between tokens: ``@import/**/url(x)`` and
  ``@import/**/"x"`` fetch, and ``url("x"/**/)`` fetches -- the
  last one slipped past the old regexes, which required ``)``
  immediately after optional whitespace following a quoted URL.
- Inside an unquoted url token, ``/*`` is literal text, not a
  comment: ``url(x.png/**/)`` fetches ``x.png/**/``.
  ``url(/**/x.png)`` is a bad-url token and fetches nothing.
- ``/*`` inside a string is literal text, not a comment.

Escapes are decoded while consuming identifiers, strings, and url
tokens (section 4.3.7), exactly once, so ``u\\72l(...)`` is the
``url`` function and ``url(\\6a avascript:...)`` has the value
``javascript:...``.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["CssToken", "tokenize_css", "strip_css_comments"]

_WS = " \t\n\r\f"
_HEX = set("0123456789abcdefABCDEF")


@dataclass(frozen=True)
class CssToken:
    """One CSS token. ``kind`` is a CSS Syntax 3 token type name
    (ident, function, at-keyword, string, bad-string, url, bad-url,
    hash, number, dimension, percentage, delim, whitespace, or a
    single-character kind such as ``(`` / ``)`` / ``:`` / ``;``).
    ``value`` is the decoded value where the spec defines one."""

    kind: str
    value: str = ""


def _is_name_start(ch: str) -> bool:
    return ch.isalpha() or ch == "_" or ord(ch) >= 0x80


def _is_name(ch: str) -> bool:
    return _is_name_start(ch) or ch.isdigit() or ch == "-"


def _valid_escape(text: str, i: int) -> bool:
    """CSS Syntax 3 4.3.8: backslash not followed by a newline."""
    return (i < len(text) and text[i] == "\\"
            and i + 1 < len(text) and text[i + 1] not in "\n\r\f")


def _consume_escape(text: str, i: int):
    """Consume an escaped code point (4.3.7). ``text[i]`` is the
    backslash. Returns (decoded_char, next_index)."""
    n = len(text)
    if i + 1 >= n:
        return "\ufffd", n
    nxt = text[i + 1]
    if nxt in _HEX:
        j = i + 1
        digits = ""
        while j < n and len(digits) < 6 and text[j] in _HEX:
            digits += text[j]
            j += 1
        if j < n and text[j] in _WS:
            j += 2 if text[j] == "\r" and j + 1 < n and text[j + 1] == "\n" else 1
        value = int(digits, 16)
        if value == 0 or value > 0x10FFFF or 0xD800 <= value <= 0xDFFF:
            return "\ufffd", j
        return chr(value), j
    return nxt, i + 2


def _starts_ident(text: str, i: int) -> bool:
    """CSS Syntax 3 4.3.9: would the next three code points start
    an identifier?"""
    n = len(text)
    if i >= n:
        return False
    ch = text[i]
    if ch == "-":
        if i + 1 >= n:
            return False
        nxt = text[i + 1]
        return (_is_name_start(nxt) or nxt == "-"
                or _valid_escape(text, i + 1))
    if _is_name_start(ch):
        return True
    return _valid_escape(text, i)


def _consume_name(text: str, i: int):
    """Consume a name (4.3.11), decoding escapes. Returns
    (decoded_name, next_index). Stops at the first code point that
    is not a name code point -- a comment therefore ends the name,
    which is why ``u/**/rl`` is two identifiers."""
    out = []
    n = len(text)
    while i < n:
        ch = text[i]
        if _is_name(ch):
            out.append(ch)
            i += 1
        elif _valid_escape(text, i):
            decoded, i = _consume_escape(text, i)
            out.append(decoded)
        else:
            break
    return "".join(out), i


def _consume_string(text: str, i: int):
    """Consume a string token (4.3.5). ``text[i]`` is the quote.
    Returns (CssToken, next_index)."""
    quote = text[i]
    i += 1
    n = len(text)
    out = []
    while i < n:
        ch = text[i]
        if ch == quote:
            return CssToken("string", "".join(out)), i + 1
        if ch in "\n\r\f":
            return CssToken("bad-string", "".join(out)), i
        if ch == "\\":
            if i + 1 >= n:
                i += 1
                continue
            if text[i + 1] in "\n\r\f":
                # Line continuation inside a string: both dropped.
                i += 2
                if text[i - 1] == "\r" and i < n and text[i] == "\n":
                    i += 1
                continue
            decoded, i = _consume_escape(text, i)
            out.append(decoded)
            continue
        out.append("\ufffd" if ch == "\x00" else ch)
        i += 1
    return CssToken("string", "".join(out)), i


def _consume_bad_url_remnants(text: str, i: int) -> int:
    """Consume the remnants of a bad url (4.3.14): up to and
    including the next ``)``, respecting escapes."""
    n = len(text)
    while i < n:
        ch = text[i]
        i += 1
        if ch == ")":
            break
        if _valid_escape(text, i - 1):
            _, i = _consume_escape(text, i - 1)
    return i


def _consume_url(text: str, i: int):
    """Consume a url token (4.3.6). ``i`` is just past ``url(``.
    Returns (CssToken, next_index). A quoted URL is NOT a url token
    in the spec: ``url("x")`` tokenizes as a function token followed
    by a string token, so the caller handles that case before
    calling this. Comments are not special here: ``/*`` inside an
    unquoted url is literal URL text (verified in Chromium)."""
    n = len(text)
    while i < n and text[i] in _WS:
        i += 1
    out = []
    while i < n:
        ch = text[i]
        if ch == ")":
            return CssToken("url", "".join(out)), i + 1
        if ch in _WS:
            while i < n and text[i] in _WS:
                i += 1
            if i >= n:
                return CssToken("url", "".join(out)), i
            if text[i] == ")":
                return CssToken("url", "".join(out)), i + 1
            return (CssToken("bad-url", "".join(out)),
                    _consume_bad_url_remnants(text, i))
        if ch in "\"'(" or (ord(ch) < 0x20 and ch not in _WS) or ch == "\x7f":
            return (CssToken("bad-url", "".join(out)),
                    _consume_bad_url_remnants(text, i))
        if ch == "\\":
            if _valid_escape(text, i):
                decoded, i = _consume_escape(text, i)
                out.append(decoded)
                continue
            return (CssToken("bad-url", "".join(out)),
                    _consume_bad_url_remnants(text, i))
        out.append("\ufffd" if ch == "\x00" else ch)
        i += 1
    return CssToken("url", "".join(out)), i


def _consume_numeric(text: str, i: int):
    """Consume a numeric token (4.3.3), simplified: the gates only
    need numbers/dimensions/percentages skipped as single tokens so
    a unit name is never mistaken for a function or keyword."""
    n = len(text)
    start = i
    if i < n and text[i] in "+-":
        i += 1
    while i < n and text[i].isdigit():
        i += 1
    if i + 1 < n and text[i] == "." and text[i + 1].isdigit():
        i += 2
        while i < n and text[i].isdigit():
            i += 1
    if i < n and text[i] in "eE":
        j = i + 1
        if j < n and text[j] in "+-":
            j += 1
        if j < n and text[j].isdigit():
            i = j
            while i < n and text[i].isdigit():
                i += 1
    if i < n and text[i] == "%":
        return CssToken("percentage", text[start:i]), i + 1
    if _starts_ident(text, i):
        unit, i = _consume_name(text, i)
        return CssToken("dimension", unit), i
    return CssToken("number", text[start:i]), i


def _starts_number(text: str, i: int) -> bool:
    n = len(text)
    if i >= n:
        return False
    ch = text[i]
    if ch in "+-":
        if i + 1 < n and text[i + 1].isdigit():
            return True
        return (i + 2 < n and text[i + 1] == "."
                and text[i + 2].isdigit())
    if ch == ".":
        return i + 1 < n and text[i + 1].isdigit()
    return ch.isdigit()


def tokenize_css(text: str) -> list:
    """Tokenize CSS text per CSS Syntax 3 section 4.3. Comments are
    consumed and produce no token (4.3.2); they still separate
    identifiers because name consumption stops at ``/``."""
    text = text or ""
    tokens = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        # Comment: consumed, no token. Unterminated comment
        # consumes the rest of the input (4.3.2).
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        if ch in _WS:
            while i < n and text[i] in _WS:
                i += 1
            tokens.append(CssToken("whitespace"))
            continue
        if ch in "\"'":
            token, i = _consume_string(text, i)
            tokens.append(token)
            continue
        if ch == "#":
            if i + 1 < n and (_is_name(text[i + 1])
                              or _valid_escape(text, i + 1)):
                name, i = _consume_name(text, i + 1)
                tokens.append(CssToken("hash", name))
            else:
                tokens.append(CssToken("delim", "#"))
                i += 1
            continue
        if ch in "()[]{}:;,":
            tokens.append(CssToken(ch))
            i += 1
            continue
        if text.startswith("<!--", i):
            tokens.append(CssToken("CDO"))
            i += 4
            continue
        if text.startswith("-->", i):
            tokens.append(CssToken("CDC"))
            i += 3
            continue
        if ch == "@":
            if _starts_ident(text, i + 1):
                name, i = _consume_name(text, i + 1)
                tokens.append(CssToken("at-keyword", name))
            else:
                tokens.append(CssToken("delim", "@"))
                i += 1
            continue
        if _starts_number(text, i):
            token, i = _consume_numeric(text, i)
            tokens.append(token)
            continue
        if _starts_ident(text, i):
            name, i = _consume_name(text, i)
            if i < n and text[i] == "(":
                # Function token. "url(" with an unquoted argument
                # is a url token instead (4.3.4); with a quoted
                # argument (after optional whitespace) it stays a
                # function token followed by a string token.
                if name.lower() == "url":
                    j = i + 1
                    while j < n and text[j] in _WS:
                        j += 1
                    if j < n and text[j] in "\"'":
                        tokens.append(CssToken("function", name))
                        i += 1
                        continue
                    token, i = _consume_url(text, i + 1)
                    tokens.append(token)
                    continue
                tokens.append(CssToken("function", name))
                i += 1
                continue
            tokens.append(CssToken("ident", name))
            continue
        tokens.append(CssToken("delim", ch))
        i += 1
    return tokens


def strip_css_comments(text: str, replacement: str = "") -> str:
    """Remove CSS comments outside strings, for the defense-in-depth
    scan in codegen.py. ``/*`` inside a string is literal and is
    kept; an escaped slash (``\\/``) does not start a comment; an
    unterminated comment consumes the rest. This is deliberately
    NOT how a browser tokenizes (a comment separates identifiers,
    it does not join them) -- codegen scans the joined text as an
    extra, safe-direction check so a comment-split keyword pointing
    at an external or unsafe URL is refused even though Chromium
    does not fetch it today."""
    text = text or ""
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in "\"'":
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                out.append(text[i])
                if text[i] == "\\" and i + 1 < n:
                    out.append(text[i + 1])
                    i += 2
                    continue
                if text[i] == quote or text[i] in "\n\r\f":
                    i += 1
                    break
                i += 1
            continue
        if ch == "\\" and i + 1 < n:
            out.append(text[i:i + 2])
            i += 2
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            out.append(replacement)
            continue
        out.append(ch)
        i += 1
    return "".join(out)
