"""Namespace-tolerant, XXE-safe XML parsing utilities."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Iterator

from defusedxml import ElementTree as DefusedET


class SafeXmlParseError(ValueError):
    """Raised when an XML payload is malformed or fails security checks."""


def parse_xml_bytes(data: bytes, source_label: str = "<bytes>") -> ET.Element:
    """Safely parse XML bytes with DTD/entity expansion protections enabled."""
    try:
        return DefusedET.fromstring(data)
    except Exception as exc:  # defusedxml raises several custom exceptions
        raise SafeXmlParseError(
            f"Failed to safely parse XML {source_label!r}: {type(exc).__name__}: {exc}"
        ) from exc


def local_name(tag: str) -> str:
    """Return the local XML tag name without any ``{namespace}`` prefix."""
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def iter_children(elem: ET.Element, name: str) -> Iterator[ET.Element]:
    for child in elem:
        if isinstance(child.tag, str) and local_name(child.tag) == name:
            yield child


def find_child(elem: ET.Element, name: str) -> ET.Element | None:
    for child in iter_children(elem, name):
        return child
    return None


def find_descendants(elem: ET.Element, name: str) -> list[ET.Element]:
    return [
        node
        for node in elem.iter()
        if isinstance(node.tag, str) and local_name(node.tag) == name
    ]


def find_descendant(elem: ET.Element, name: str) -> ET.Element | None:
    for node in elem.iter():
        if isinstance(node.tag, str) and local_name(node.tag) == name:
            return node
    return None


def child_text(elem: ET.Element, name: str) -> str | None:
    child = find_child(elem, name)
    if child is None or child.text is None:
        return None
    text = child.text.strip()
    return text if text else None


def child_raw_text(elem: ET.Element, name: str) -> str:
    """Return child text without stripping internal formatting (for HTML payloads)."""
    child = find_child(elem, name)
    if child is None or child.text is None:
        return ""
    return child.text


def parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    lowered = value.strip().lower()
    if lowered in ("true", "1", "yes"):
        return True
    if lowered in ("false", "0", "no"):
        return False
    return default


def parse_float(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    try:
        return float(value.strip())
    except ValueError:
        return None


def parse_int(value: str | None, default: int = 0) -> int:
    if value is None or not value.strip():
        return default
    try:
        return int(float(value.strip()))
    except ValueError:
        return default
