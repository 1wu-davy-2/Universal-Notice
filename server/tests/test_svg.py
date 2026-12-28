"""Unit tests for the safe SVG validator (``app.svg.validate_icon_svg``)."""

from __future__ import annotations

import pytest

from app.svg import MAX_SVG_LENGTH, validate_icon_svg

VALID_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 108 108">'
    '<rect x="2" y="2" width="104" height="104" rx="25" fill="#FF6900"/>'
    '<path d="M39 76 V34 L69 74 V32" fill="none" stroke="#FFFFFF" stroke-width="12"/>'
    '<circle cx="82" cy="27" r="7" fill="#FFFFFF"/></svg>'
)


def test_valid_svg_is_re_serialized_with_xmlns():
    out = validate_icon_svg(VALID_SVG)
    assert isinstance(out, str)
    assert 'xmlns="http://www.w3.org/2000/svg"' in out
    assert "<svg" in out and "</svg>" in out
    # whitelisted geometry survives
    assert "M39 76 V34" in out
    assert "#FF6900" in out


def test_valid_svg_accepts_whitespace_and_pretty_format():
    pretty = "\n  <svg viewBox='0 0 10 10'>\n    <circle cx='5' cy='5' r='2'/>\n  </svg>\n"
    out = validate_icon_svg(pretty)
    assert "xmlns" in out
    assert "<circle" in out


@pytest.mark.parametrize(
    "raw",
    [
        None,
        123,
        "",
        "   ",
        "<svg></svg>" + "x" * MAX_SVG_LENGTH,
    ],
)
def test_invalid_length_or_type_raises(raw):
    with pytest.raises(ValueError):
        validate_icon_svg(raw)


@pytest.mark.parametrize(
    "raw",
    [
        "<?xml version='1.0'?><svg></svg>",
        "<div><svg></svg></div>",
        "<svg>",
        VALID_SVG + "<div>",
    ],
)
def test_must_open_and_close_with_svg(raw):
    with pytest.raises(ValueError):
        validate_icon_svg(raw)


@pytest.mark.parametrize(
    "raw",
    [
        '<svg><script>alert(1)</script></svg>',
        '<svg><style>body{display:none}</style></svg>',
        '<svg><foreignObject></foreignObject></svg>',
        '<svg><iframe src="https://evil.example"></iframe></svg>',
        '<svg><image href="https://evil.example/x.png"/></svg>',
        '<svg><use href="#x"/></svg>',
        "<svg><!DOCTYPE html></svg>",
        "<svg><!ENTITY x 'y'></svg>",
        '<svg><rect onclick="alert(1)"/></svg>',
        '<svg><rect onload="alert(1)"/></svg>',
        '<svg><rect fill="javascript:alert(1)"/></svg>',
        '<svg><rect fill="data:image/png;base64,AAAA"/></svg>',
        '<svg><rect href="https://evil.example/x"/></svg>',
        '<svg><rect fill="http://evil.example/x"/></svg>',
    ],
)
def test_forbidden_content_raises(raw):
    with pytest.raises(ValueError):
        validate_icon_svg(raw)


def test_bad_xml_parsing_raises():
    with pytest.raises(ValueError):
        validate_icon_svg("<svg><circle cx='5' cy='5' r='2'/><svg>")


@pytest.mark.parametrize(
    "raw",
    [
        "<svg><div></div></svg>",
        "<svg><table><tr><td>x</td></tr></table></svg>",
        "<svg><script/></svg>",
    ],
)
def test_disallowed_tag_raises(raw):
    with pytest.raises(ValueError):
        validate_icon_svg(raw)


@pytest.mark.parametrize(
    "raw",
    [
        '<svg><rect class="evil"/></svg>',
        '<svg><rect href="https://example.com"/></svg>',
        '<svg><rect onmouseover="alert(1)"/></svg>',
    ],
)
def test_disallowed_attribute_raises(raw):
    with pytest.raises(ValueError):
        validate_icon_svg(raw)


def test_text_content_is_rejected():
    with pytest.raises(ValueError):
        validate_icon_svg("<svg><text>hello</text></svg>")


def test_xmlns_namespace_url_is_allowed():
    # The w3.org SVG namespace is the only permitted http reference.
    out = validate_icon_svg('<svg xmlns="http://www.w3.org/2000/svg"><circle r="1"/></svg>')
    assert "http://www.w3.org/2000/svg" in out
