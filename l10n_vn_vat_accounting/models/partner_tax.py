"""Pure-Python validators for Vietnamese partner tax codes (MST) and addresses.

The MST (ma so thue) is the canonical taxpayer identifier issued by the
General Department of Taxation (Tong cuc Thue). Two shapes circulate in
practice:

* **10 digits** — issued to a legal entity (doanh nghiep, hop tac xa,
  to chuc) or an individual taxpayer.
* **13 digits** in the form ``XXXXXXXXXX-YYY`` — issued to a *don vi
  truc thuoc* (dependent unit / branch) of a parent legal entity. The
  first ten digits repeat the parent MST; the trailing three digits are
  the branch ordinal (``001``, ``002``, ...).

The tenth digit of the root section is a checksum derived from the
preceding nine digits via the weight vector

    weights = (31, 29, 23, 19, 17, 13, 7, 5, 3)
    check   = 10 - sum(digit[i] * weight[i]) % 11

When the sum is divisible by 11 the formula yields 10, which is not a
valid base-10 digit; the tax authority simply never issues that code,
so this module rejects it. The same algorithm appears in OCA's
``l10n_vn`` addon and in the GDT's public reference implementation.

The Odoo model in :mod:`res_partner` calls these helpers from an
``@api.constrains`` so format / checksum failures surface as Odoo
``ValidationError`` instead of corrupting the partner record.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

# MST format -----------------------------------------------------------------

MST_ROOT_RE = re.compile(r"^\d{10}$")
MST_BRANCH_RE = re.compile(r"^\d{10}-\d{3}$")
MST_DIGITS_ONLY_13_RE = re.compile(r"^\d{13}$")

MST_CHECKSUM_WEIGHTS = (31, 29, 23, 19, 17, 13, 7, 5, 3)

ROOT_LENGTH = 10
BRANCH_LENGTH = 3


class MstFormatError(ValueError):
    """Raised when an MST fails format or checksum validation."""


@dataclass(frozen=True)
class MstIdentity:
    """A parsed, canonical Vietnamese tax code."""

    root: str
    branch: Optional[str] = None

    @property
    def is_branch(self) -> bool:
        return self.branch is not None

    @property
    def canonical(self) -> str:
        if self.branch:
            return f"{self.root}-{self.branch}"
        return self.root

    @property
    def parent_canonical(self) -> str:
        return self.root


def _strip_separators(value: str) -> str:
    return re.sub(r"[\s.\-]", "", value or "")


def normalize_mst(value: str) -> str:
    """Return the canonical hyphenated form of a Vietnamese MST.

    Accepts loose input — internal whitespace, dots, or stray hyphens —
    and emits either ``DDDDDDDDDD`` (10-digit root) or
    ``DDDDDDDDDD-DDD`` (13-digit branch). Raises :class:`MstFormatError`
    when the cleaned value is neither shape.
    """
    cleaned = _strip_separators(value)
    if not cleaned:
        raise MstFormatError("MST is empty")
    if len(cleaned) == ROOT_LENGTH and cleaned.isdigit():
        return cleaned
    if len(cleaned) == ROOT_LENGTH + BRANCH_LENGTH and cleaned.isdigit():
        return f"{cleaned[:ROOT_LENGTH]}-{cleaned[ROOT_LENGTH:]}"
    raise MstFormatError(
        f"MST {value!r} must be 10 digits or 13 digits (XXXXXXXXXX-YYY); "
        f"got {len(cleaned)} digit-like character(s)"
    )


def compute_check_digit(first_nine: str) -> int:
    """Return the expected 10th digit of an MST root.

    ``first_nine`` must already be a 9-character ASCII-digit string —
    callers (typically :func:`normalize_mst`) are responsible for
    cleaning the input. The function returns 10 when the input would
    map to an unissuable MST; :func:`validate_mst_checksum` treats that
    as a rejection because no real Vietnamese tax code carries 10 as a
    single trailing digit.
    """
    if len(first_nine) != 9 or not first_nine.isdigit():
        raise MstFormatError(
            f"check-digit input must be 9 digits, got {first_nine!r}"
        )
    weighted = sum(
        int(digit) * weight
        for digit, weight in zip(first_nine, MST_CHECKSUM_WEIGHTS)
    )
    return 10 - weighted % 11


def validate_mst_checksum(root: str) -> None:
    if not MST_ROOT_RE.match(root or ""):
        raise MstFormatError(f"MST root must be exactly 10 digits, got {root!r}")
    expected = compute_check_digit(root[:9])
    actual = int(root[9])
    if expected != actual:
        raise MstFormatError(
            f"MST {root!r} fails checksum: digit 10 is {actual}, expected {expected}"
        )


def validate_mst(value: str) -> MstIdentity:
    """Validate format + checksum and return a canonical :class:`MstIdentity`."""
    normalized = normalize_mst(value)
    if "-" in normalized:
        root, branch = normalized.split("-", 1)
    else:
        root, branch = normalized, None
    validate_mst_checksum(root)
    if branch is not None and not re.fullmatch(r"\d{3}", branch):
        raise MstFormatError(
            f"MST branch suffix must be exactly 3 digits, got {branch!r}"
        )
    return MstIdentity(root=root, branch=branch)


def split_branch(value: str) -> Optional[str]:
    """Return the 3-digit branch suffix of an MST, or ``None`` if absent."""
    identity = validate_mst(value)
    return identity.branch


# Vietnamese address helpers -------------------------------------------------

VN_ADDRESS_PART_NAMES = ("street", "ward", "district", "province")


def format_vn_address(
    street: Optional[str] = None,
    ward: Optional[str] = None,
    district: Optional[str] = None,
    province: Optional[str] = None,
) -> str:
    """Assemble a Vietnamese-style formal address from its parts.

    Order follows the conventional Vietnamese postal format:
    ``<street>, <ward>, <district>, <province>``. Empty / ``None``
    components are skipped so the helper degrades gracefully when only
    the province is known. Whitespace inside each part is collapsed but
    the part itself is otherwise preserved — diacritics and case are
    caller-controlled.
    """
    parts = []
    for part in (street, ward, district, province):
        if part is None:
            continue
        cleaned = re.sub(r"\s+", " ", str(part)).strip()
        if cleaned:
            parts.append(cleaned)
    return ", ".join(parts)


def address_dict_to_string(values: dict) -> str:
    """Convenience wrapper that reads VN_ADDRESS_PART_NAMES out of a dict."""
    return format_vn_address(
        street=values.get("street"),
        ward=values.get("ward"),
        district=values.get("district"),
        province=values.get("province"),
    )
