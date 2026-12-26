"""Deterministic server-side normalization helpers for Milestone 3 domain identifiers."""

from __future__ import annotations

import re

_STRIP_SPACE_HYPHEN_RE = re.compile(r"[\s-]+")
_ASCII_ALNUM_RE = re.compile(r"^[A-Z0-9]+$", re.ASCII)

REGISTRATION_MAX_LENGTH = 32
VIN_OR_CHASSIS_MAX_LENGTH = 64
VEHICLE_CODE_MAX_LENGTH = 40
VENDOR_CODE_MAX_LENGTH = 40
PART_SKU_MAX_LENGTH = 64
PART_CATEGORY_MAX_LENGTH = 64


def _normalize_alnum_identifier(
    value: str,
    *,
    field_label: str,
    max_length: int,
) -> tuple[str, str]:
    """Return (trimmed_display, normalized_ascii_alnum) or raise ValueError."""
    display = value.strip()
    if not display:
        raise ValueError(f"{field_label} must not be blank.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in display):
        raise ValueError(f"{field_label} must not contain control characters.")
    if len(display) > max_length:
        raise ValueError(f"{field_label} must be at most {max_length} characters.")

    normalized = _STRIP_SPACE_HYPHEN_RE.sub("", display.upper())
    if not normalized or len(normalized) > max_length or not _ASCII_ALNUM_RE.match(normalized):
        raise ValueError(
            f"{field_label} must contain only ASCII letters, digits, spaces, and hyphens."
        )
    return display, normalized


def parse_registration_no(value: str) -> tuple[str, str]:
    """Trim and normalize a vehicle registration plate to (display, normalized)."""
    return _normalize_alnum_identifier(
        value,
        field_label="Registration number",
        max_length=REGISTRATION_MAX_LENGTH,
    )


def normalize_registration_no(value: str) -> str:
    """Compute canonical uppercase ASCII alphanumeric registration number (1-32 chars)."""
    _, normalized = parse_registration_no(value)
    return normalized


def parse_vin_or_chassis(value: str) -> tuple[str, str]:
    """Trim and normalize a VIN/chassis string to (display, normalized)."""
    return _normalize_alnum_identifier(
        value,
        field_label="VIN/chassis identifier",
        max_length=VIN_OR_CHASSIS_MAX_LENGTH,
    )


def normalize_vin_or_chassis(value: str) -> str:
    """Compute canonical uppercase ASCII alphanumeric VIN/chassis identifier (1-64 chars)."""
    _, normalized = parse_vin_or_chassis(value)
    return normalized


def normalize_code(value: str, *, field_label: str, max_length: int) -> str:
    """Trim outer whitespace and uppercase a catalog code/SKU/category without dropping chars."""
    cleaned = value.strip().upper()
    if not cleaned:
        raise ValueError(f"{field_label} must not be blank.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise ValueError(f"{field_label} must not contain control characters.")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_label} must be at most {max_length} characters.")
    return cleaned


def clean_nonblank_text(value: str, *, field_label: str, max_length: int) -> str:
    """Trim outer whitespace and reject blank or over-length text values."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_label} must not be blank.")
    if any(ord(ch) == 0 for ch in cleaned):
        raise ValueError(f"{field_label} must not contain null bytes.")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_label} must be at most {max_length} characters.")
    return cleaned
