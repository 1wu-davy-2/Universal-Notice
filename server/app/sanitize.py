"""HTML sanitising for ``format=html`` notifications (nh3 allowlist, contract §3.3)."""

from __future__ import annotations

import nh3

# Tags allowed in stored HTML bodies.
ALLOWED_TAGS: set[str] = {
    "p",
    "br",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "s",
    "ul",
    "ol",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "blockquote",
    "pre",
    "code",
    "a",
    "hr",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
    "span",
    "div",
}

# ``a[href]`` (http/https/mailto only; ``rel`` is forced by nh3 via ``link_rel``), ``title`` everywhere.
ALLOWED_ATTRIBUTES: dict[str, set[str]] = {
    "a": {"href", "title"},
    "*": {"title"},
}

ALLOWED_URL_SCHEMES: set[str] = {"http", "https", "mailto"}

# Elements whose whole content is dropped (script/style bodies must not leak as text).
STRIP_CONTENT_TAGS: set[str] = {"script", "style"}


def sanitize_html(html: str) -> str:
    """Clean untrusted HTML with a strict allowlist and return safe markup."""
    if not html:
        return ""
    return nh3.clean(
        html,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes=ALLOWED_URL_SCHEMES,
        url_relative="deny",
        link_rel="noopener noreferrer",
        strip_comments=True,
        clean_content_tags=STRIP_CONTENT_TAGS,
    )
