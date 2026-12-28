"""Safe SVG icon validation for source and push-level source overrides.

The validator enforces a strict whitelist of SVG elements/attributes and returns a
re-serialized, namespace-normalized SVG string. Anything suspicious (script, style,
external references, event handlers, markup declarations, non-SVG tags) raises
``ValueError`` which the pydantic layer translates into a 422 ``validation_error``.
"""

from __future__ import annotations

import re
from xml.etree import ElementTree as ET

MAX_SVG_LENGTH = 4096

ALLOWED_TAGS = {
    "svg",
    "g",
    "path",
    "circle",
    "rect",
    "line",
    "polyline",
    "polygon",
    "ellipse",
    "defs",
    "linearGradient",
    "radialGradient",
    "stop",
    "clipPath",
}

ALLOWED_ATTRS = {
    "xmlns",
    "viewBox",
    "width",
    "height",
    "x",
    "y",
    "x1",
    "y1",
    "x2",
    "y2",
    "cx",
    "cy",
    "r",
    "rx",
    "ry",
    "d",
    "points",
    "fill",
    "fill-opacity",
    "fill-rule",
    "stroke",
    "stroke-width",
    "stroke-opacity",
    "stroke-linecap",
    "stroke-linejoin",
    "stroke-dasharray",
    "opacity",
    "transform",
    "id",
    "offset",
    "stop-color",
    "stop-opacity",
    "clip-path",
    "clipPathUnits",
    "gradientUnits",
    "gradientTransform",
    "preserveAspectRatio",
    "version",
    "role",
    "aria-label",
    "aria-hidden",
}

# Forbidden substrings (case-insensitive). Kept lowercase; the input is lowered
# before scanning.
_FORBIDDEN_SUBSTRINGS = (
    "<!doctype",
    "<!entity",
    "<script",
    "<style",
    "<foreignobject",
    "<iframe",
    "<image",
    "<use",
    "javascript:",
    "data:",
)

_ON_HANDLER_RE = re.compile(r"on[a-z]+\s*=")
_XMLNS_DECL_RE = re.compile(r"\sxmlns(:\w+)?\s*=\s*[\"'][^\"']*[\"']")
_URL_RE = re.compile(r"https?://", re.I)

SVG_NAMESPACE = "http://www.w3.org/2000/svg"


def _local_name(name: str) -> str:
    """Strip an XML namespace prefix (``{ns}local``) back to the local name."""
    return name.split("}", 1)[-1]


def _validate_node(element: ET.Element) -> None:
    tag = _local_name(element.tag)
    if tag not in ALLOWED_TAGS:
        raise ValueError(f"icon_svg contains unsupported tag: {tag}")

    if element.text is not None and element.text.strip():
        raise ValueError("icon_svg must not contain text content")
    if element.tail is not None and element.tail.strip():
        raise ValueError("icon_svg must not contain text content")

    for attr in element.attrib:
        if _local_name(attr) not in ALLOWED_ATTRS:
            raise ValueError(f"icon_svg contains unsupported attribute: {_local_name(attr)}")

    for child in element:
        _validate_node(child)


def _clone(src: ET.Element, dst: ET.Element) -> None:
    """Copy whitelisted tags/attributes from ``src`` into a sanitized ``dst`` tree."""
    for key, value in src.attrib.items():
        attr = _local_name(key)
        if attr in ALLOWED_ATTRS and attr != "xmlns":
            dst.set(attr, value)
    for child in src:
        child_tag = _local_name(child.tag)
        if child_tag not in ALLOWED_TAGS:
            continue
        new_child = ET.SubElement(dst, child_tag)
        _clone(child, new_child)


def validate_icon_svg(raw: str) -> str:
    """Validate an SVG icon and return a re-serialized safe SVG string.

    Raises ``ValueError`` when the input is not a string, is empty/too long, does
    not open/close with ``<svg``/``</svg>``, contains forbidden markup or external
    references, fails XML parsing, or uses a non-whitelisted tag/attribute.
    """
    if not isinstance(raw, str):
        raise ValueError("icon_svg must be a string")

    stripped = raw.strip()
    if not stripped or len(stripped) > MAX_SVG_LENGTH:
        raise ValueError("icon_svg must be between 1 and 4096 characters")

    lowered = stripped.lower()
    if not lowered.startswith("<svg"):
        raise ValueError("icon_svg must start with <svg")
    if not lowered.endswith("</svg>"):
        raise ValueError("icon_svg must end with </svg>")

    for forbidden in _FORBIDDEN_SUBSTRINGS:
        if forbidden in lowered:
            raise ValueError(f"icon_svg contains forbidden content: {forbidden}")
    if _ON_HANDLER_RE.search(lowered):
        raise ValueError("icon_svg must not contain event handler attributes")

    # Namespace declarations are the only allowed http(s) references; strip them
    # before scanning for external links.
    without_xmlns = _XMLNS_DECL_RE.sub("", lowered)
    if _URL_RE.search(without_xmlns):
        raise ValueError("icon_svg must not contain external http(s) links")

    try:
        parsed = ET.fromstring(stripped)
    except ET.ParseError as exc:
        raise ValueError(f"icon_svg is not valid SVG: {exc}") from None

    _validate_node(parsed)

    root = ET.Element("svg", {"xmlns": SVG_NAMESPACE})
    _clone(parsed, root)
    return ET.tostring(root, encoding="unicode")
