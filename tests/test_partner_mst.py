"""Validation tests for the Vietnamese partner MST + address layer.

Covers:
  1. MST root checksum algorithm — accept known-good MSTs, reject
     mutated ones, reject every MST whose computed check digit is 10
     (unissuable per General Department of Taxation convention).
  2. MST normalization — strip whitespace, dots, stray hyphens, and
     emit either the canonical 10-digit root or the
     ``XXXXXXXXXX-YYY`` branch shape.
  3. MstIdentity dataclass — root, branch, is_branch, canonical, and
     parent_canonical properties.
  4. Branch suffix handling — must be exactly 3 digits.
  5. Vietnamese address formatting helper — order, skipping empty
     parts, whitespace collapsing.
  6. Module wiring — partner_tax + res_partner registered in
     models/__init__.py and importable without an Odoo runtime.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ADDON_NAME = "l10n_vn_vat_accounting"
ADDON_ROOT = Path(__file__).resolve().parent.parent / ADDON_NAME

sys.path.insert(0, str(ADDON_ROOT.parent))
from l10n_vn_vat_accounting.models import partner_tax  # noqa: E402


# Real-world-shaped MSTs whose checksum digit was hand-derived below.
# Each tuple is (mst, first_nine, weighted_sum, expected_check_digit).
VALID_MST_VECTORS = [
    ("0100109106", "010010910", 114, 6),
    ("3100159751", "310015975", 317, 1),
    ("0100150619", "010015061", 144, 9),
]

VALID_MST_ROOTS = [vec[0] for vec in VALID_MST_VECTORS]


# --- checksum algorithm ------------------------------------------------------


@pytest.mark.parametrize("mst,first_nine,weighted,check", VALID_MST_VECTORS)
def test_compute_check_digit_matches_hand_derived(mst, first_nine, weighted, check):
    assert sum(
        int(d) * w for d, w in zip(first_nine, partner_tax.MST_CHECKSUM_WEIGHTS)
    ) == weighted
    assert partner_tax.compute_check_digit(first_nine) == check
    assert int(mst[9]) == check


def test_compute_check_digit_returns_ten_when_sum_divisible_by_eleven():
    """sum=22 -> 22 % 11 == 0 -> 10 - 0 == 10 (unissuable MST)."""
    assert partner_tax.compute_check_digit("000000024") == 10


@pytest.mark.parametrize("bad", ["", "12345678", "1234567890", "01234567a"])
def test_compute_check_digit_rejects_non_nine_digit(bad):
    with pytest.raises(partner_tax.MstFormatError):
        partner_tax.compute_check_digit(bad)


@pytest.mark.parametrize("mst", VALID_MST_ROOTS)
def test_validate_mst_checksum_accepts_known_good(mst):
    partner_tax.validate_mst_checksum(mst)


@pytest.mark.parametrize("mst", VALID_MST_ROOTS)
def test_validate_mst_checksum_rejects_mutated_last_digit(mst):
    expected = int(mst[9])
    wrong = (expected + 3) % 10
    mutated = f"{mst[:9]}{wrong}"
    assert mutated != mst
    with pytest.raises(partner_tax.MstFormatError):
        partner_tax.validate_mst_checksum(mutated)


def test_validate_mst_checksum_rejects_unissuable_check_digit_ten():
    """For digits 0..9 in slot 10 with first-nine '000000024', the
    expected check is 10 — meaning every 0000000240..0000000249 fails."""
    for trailing in range(10):
        with pytest.raises(partner_tax.MstFormatError):
            partner_tax.validate_mst_checksum(f"000000024{trailing}")


@pytest.mark.parametrize(
    "bad",
    ["", "12345", "123456789", "12345678901", "0100109106-001", "01001091AB"],
)
def test_validate_mst_checksum_requires_ten_digits(bad):
    with pytest.raises(partner_tax.MstFormatError):
        partner_tax.validate_mst_checksum(bad)


# --- normalize_mst -----------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("0100109106", "0100109106"),
        ("  0100109106  ", "0100109106"),
        ("01 00 10 91 06", "0100109106"),
        ("01.00.10.91.06", "0100109106"),
        ("010-010-9106", "0100109106"),
        ("0100109106-001", "0100109106-001"),
        ("0100109106001", "0100109106-001"),
        ("0100109106 - 001", "0100109106-001"),
        ("0100.109.106.001", "0100109106-001"),
    ],
)
def test_normalize_mst_canonicalizes_loose_input(raw, expected):
    assert partner_tax.normalize_mst(raw) == expected


@pytest.mark.parametrize(
    "bad",
    [
        "",
        None,
        "    ",
        "12345",
        "12345678901",  # 11 digits — between 10 and 13
        "12345678901234",  # 14 digits — too long
        "01001091AB",  # non-digit infiltrates 10-character slot
        "abcdefghij",
    ],
)
def test_normalize_mst_rejects_invalid_shape(bad):
    with pytest.raises(partner_tax.MstFormatError):
        partner_tax.normalize_mst(bad)


# --- validate_mst end-to-end -------------------------------------------------


@pytest.mark.parametrize("mst", VALID_MST_ROOTS)
def test_validate_mst_returns_root_identity(mst):
    identity = partner_tax.validate_mst(mst)
    assert identity.root == mst
    assert identity.branch is None
    assert identity.is_branch is False
    assert identity.canonical == mst
    assert identity.parent_canonical == mst


@pytest.mark.parametrize("mst", VALID_MST_ROOTS)
def test_validate_mst_returns_branch_identity(mst):
    raw = f"{mst}-001"
    identity = partner_tax.validate_mst(raw)
    assert identity.root == mst
    assert identity.branch == "001"
    assert identity.is_branch is True
    assert identity.canonical == raw
    assert identity.parent_canonical == mst


def test_validate_mst_accepts_thirteen_digit_concatenated_form():
    identity = partner_tax.validate_mst("0100109106002")
    assert identity.root == "0100109106"
    assert identity.branch == "002"
    assert identity.canonical == "0100109106-002"


def test_validate_mst_rejects_branch_with_wrong_segment_length():
    with pytest.raises(partner_tax.MstFormatError):
        partner_tax.validate_mst("0100109106-12")
    with pytest.raises(partner_tax.MstFormatError):
        partner_tax.validate_mst("0100109106-1234")


def test_validate_mst_rejects_bad_checksum_in_branch_form():
    with pytest.raises(partner_tax.MstFormatError):
        partner_tax.validate_mst("0100109100-001")


def test_split_branch_returns_branch_or_none():
    assert partner_tax.split_branch("0100109106") is None
    assert partner_tax.split_branch("0100109106-007") == "007"


# --- format_vn_address -------------------------------------------------------


def test_format_vn_address_orders_parts_street_first():
    result = partner_tax.format_vn_address(
        street="123 Le Loi",
        ward="Ben Nghe",
        district="Quan 1",
        province="TP. Ho Chi Minh",
    )
    assert result == "123 Le Loi, Ben Nghe, Quan 1, TP. Ho Chi Minh"


def test_format_vn_address_skips_missing_parts():
    result = partner_tax.format_vn_address(
        street="50 Nguyen Hue",
        province="Ha Noi",
    )
    assert result == "50 Nguyen Hue, Ha Noi"


def test_format_vn_address_returns_empty_string_for_all_none():
    assert partner_tax.format_vn_address() == ""


def test_format_vn_address_treats_blank_parts_as_missing():
    result = partner_tax.format_vn_address(
        street="",
        ward="   ",
        district=None,
        province="Da Nang",
    )
    assert result == "Da Nang"


def test_format_vn_address_collapses_internal_whitespace():
    result = partner_tax.format_vn_address(
        street="  123   Le   Loi  ",
        province="  TP.  HCM  ",
    )
    assert result == "123 Le Loi, TP. HCM"


def test_address_dict_to_string_reads_keys_from_dict():
    result = partner_tax.address_dict_to_string({
        "street": "1 Trang Tien",
        "ward": "Trang Tien",
        "district": "Hoan Kiem",
        "province": "Ha Noi",
        "country": "Vietnam",  # ignored
    })
    assert result == "1 Trang Tien, Trang Tien, Hoan Kiem, Ha Noi"


def test_vn_address_part_names_listed_in_canonical_order():
    assert partner_tax.VN_ADDRESS_PART_NAMES == (
        "street",
        "ward",
        "district",
        "province",
    )


# --- module wiring -----------------------------------------------------------


def test_models_init_registers_partner_tax_and_res_partner():
    init_text = (ADDON_ROOT / "models" / "__init__.py").read_text(encoding="utf-8")
    assert "from . import partner_tax" in init_text
    assert "from . import res_partner" in init_text


def test_res_partner_module_imports_without_odoo():
    """Mirrors the safeguard in account_move.py — the model module must
    survive being imported by pytest without an Odoo registry."""
    from l10n_vn_vat_accounting.models import res_partner

    assert res_partner.partner_tax is partner_tax
    assert res_partner.VN_COUNTRY_CODE == "VN"


def test_mst_identity_is_immutable():
    identity = partner_tax.MstIdentity(root="0100109106", branch="001")
    with pytest.raises(Exception):
        identity.root = "9999999999"  # frozen dataclass


def test_mst_checksum_weights_are_the_canonical_vector():
    assert partner_tax.MST_CHECKSUM_WEIGHTS == (31, 29, 23, 19, 17, 13, 7, 5, 3)
