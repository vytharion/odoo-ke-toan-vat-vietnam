"""Validation tests for the hoa don GTGT invoice numbering layer.

Covers:
  1. mau_so format validators (TT39 + TT78 regimes).
  2. ky_hieu format validators (TT39 + TT78 regimes).
  3. Regime-coherence: mau_so and ky_hieu must come from the same TT.
  4. Sequence-code naming used to key ir.sequence per
     (company, mau_so, ky_hieu).
  5. InvoiceNumberSequence: monotonic, gap-free, padded output, reset.
  6. ir_sequence_data.xml seed file: well-formed, has the no_gap default
     sequence record, registered in the manifest after the chart of
     accounts (so account references resolve at install time).
"""

from __future__ import annotations

import ast
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ADDON_NAME = "l10n_vn_vat_accounting"
ADDON_ROOT = Path(__file__).resolve().parent.parent / ADDON_NAME
DATA_DIR = ADDON_ROOT / "data"
IR_SEQUENCE_XML = DATA_DIR / "ir_sequence_data.xml"

sys.path.insert(0, str(ADDON_ROOT.parent))
from l10n_vn_vat_accounting.models import invoice_sequence  # noqa: E402


# --- mau_so validators -------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    ["01GTKT0/001", "01GTKT3/001", "02GTTT0/002", "07KPTQ0/001"],
)
def test_mau_so_tt39_accepted(value):
    assert invoice_sequence.validate_mau_so(value) == "tt39"


@pytest.mark.parametrize("value", ["1", "2", "3", "4", "5", "6"])
def test_mau_so_tt78_accepted(value):
    assert invoice_sequence.validate_mau_so(value) == "tt78"


@pytest.mark.parametrize(
    "value",
    [
        "",
        "0",
        "7",
        "10",
        "01GTKT",
        "01gtkt0/001",
        "01-GTKT0/001",
        "01GTKT0-001",
        "01GTKT0/01",
        "1A",
    ],
)
def test_mau_so_rejects_invalid_input(value):
    with pytest.raises(invoice_sequence.InvoiceFormatError):
        invoice_sequence.validate_mau_so(value)


# --- ky_hieu validators ------------------------------------------------------


@pytest.mark.parametrize("value", ["AA/24E", "BB/24P", "ZZ/25T"])
def test_ky_hieu_tt39_accepted(value):
    assert invoice_sequence.validate_ky_hieu(value) == "tt39"


@pytest.mark.parametrize("value", ["C24TAA", "K24TAB", "C25ABC"])
def test_ky_hieu_tt78_accepted(value):
    assert invoice_sequence.validate_ky_hieu(value) == "tt78"


@pytest.mark.parametrize(
    "value",
    [
        "",
        "AA-24E",
        "aa/24E",
        "AA/24",
        "AAA/24E",
        "A24TAA",
        "C2TAA",
        "C24taa",
        "C24TA",
        "Z24TAA",  # only C or K allowed in TT78
    ],
)
def test_ky_hieu_rejects_invalid_input(value):
    with pytest.raises(invoice_sequence.InvoiceFormatError):
        invoice_sequence.validate_ky_hieu(value)


# --- regime coherence --------------------------------------------------------


def test_invoice_identity_accepts_pure_tt39():
    identity = invoice_sequence.validate_invoice_identity("01GTKT0/001", "AA/24E")
    assert identity.regime == "tt39"
    assert identity.is_tt39 and not identity.is_tt78


def test_invoice_identity_accepts_pure_tt78():
    identity = invoice_sequence.validate_invoice_identity("1", "C24TAA")
    assert identity.regime == "tt78"
    assert identity.is_tt78 and not identity.is_tt39


def test_invoice_identity_rejects_mixed_regimes():
    with pytest.raises(invoice_sequence.InvoiceFormatError) as excinfo:
        invoice_sequence.validate_invoice_identity("1", "AA/24E")
    assert "same regulation" in str(excinfo.value)

    with pytest.raises(invoice_sequence.InvoiceFormatError):
        invoice_sequence.validate_invoice_identity("01GTKT0/001", "C24TAA")


# --- sequence-code naming ----------------------------------------------------


def test_sequence_code_includes_company_mau_and_symbol():
    code = invoice_sequence.make_sequence_code(7, "1", "C24TAA")
    assert code == "vn.gtgt.7.1.C24TAA"


def test_sequence_code_uses_custom_prefix():
    code = invoice_sequence.make_sequence_code(
        3, "01GTKT0/001", "AA/24E", prefix="custom.gtgt"
    )
    assert code == "custom.gtgt.3.01GTKT0/001.AA/24E"


def test_sequence_code_validates_inputs():
    with pytest.raises(invoice_sequence.InvoiceFormatError):
        invoice_sequence.make_sequence_code(1, "bogus", "AA/24E")


# --- InvoiceNumberSequence ---------------------------------------------------


@pytest.fixture
def fresh_sequence() -> invoice_sequence.InvoiceNumberSequence:
    return invoice_sequence.InvoiceNumberSequence(
        company_id=1, mau_so="1", ky_hieu="C24TAA"
    )


def test_sequence_starts_at_one(fresh_sequence):
    assert fresh_sequence.peek() == "00000001"
    assert fresh_sequence.last_issued is None


def test_sequence_monotonic_gap_free(fresh_sequence):
    issued = [fresh_sequence.next() for _ in range(5)]
    assert issued == ["00000001", "00000002", "00000003", "00000004", "00000005"]
    assert fresh_sequence.last_issued == 5
    assert fresh_sequence.peek() == "00000006"


def test_sequence_padding_can_be_overridden():
    seq = invoice_sequence.InvoiceNumberSequence(
        company_id=1, mau_so="1", ky_hieu="C24TAA", padding=4
    )
    assert seq.next() == "0001"
    assert seq.next() == "0002"


def test_sequence_reset_returns_to_start():
    seq = invoice_sequence.InvoiceNumberSequence(
        company_id=1, mau_so="1", ky_hieu="C24TAA"
    )
    seq.next()
    seq.next()
    seq.reset()
    assert seq.last_issued is None
    assert seq.peek() == "00000001"
    assert seq.next() == "00000001"


def test_sequence_reset_to_custom_start():
    seq = invoice_sequence.InvoiceNumberSequence(
        company_id=1, mau_so="1", ky_hieu="C24TAA"
    )
    seq.reset(start=42)
    assert seq.peek() == "00000042"
    assert seq.next() == "00000042"
    assert seq.next() == "00000043"


def test_sequence_rejects_invalid_identity_at_construction():
    with pytest.raises(invoice_sequence.InvoiceFormatError):
        invoice_sequence.InvoiceNumberSequence(
            company_id=1, mau_so="bogus", ky_hieu="C24TAA"
        )


def test_sequence_rejects_invalid_padding():
    with pytest.raises(ValueError):
        invoice_sequence.InvoiceNumberSequence(
            company_id=1, mau_so="1", ky_hieu="C24TAA", padding=0
        )


def test_sequence_rejects_invalid_reset_start(fresh_sequence):
    with pytest.raises(ValueError):
        fresh_sequence.reset(start=0)


def test_sequence_code_property_matches_helper(fresh_sequence):
    assert fresh_sequence.code == invoice_sequence.make_sequence_code(
        1, "1", "C24TAA"
    )


# --- format_invoice_number ---------------------------------------------------


def test_format_invoice_number_pads_to_default_eight():
    assert invoice_sequence.format_invoice_number(42) == "00000042"


def test_format_invoice_number_respects_explicit_padding():
    assert invoice_sequence.format_invoice_number(7, padding=3) == "007"


def test_format_invoice_number_rejects_zero_or_negative():
    with pytest.raises(ValueError):
        invoice_sequence.format_invoice_number(0)
    with pytest.raises(ValueError):
        invoice_sequence.format_invoice_number(-1)


# --- ir_sequence_data.xml seed ----------------------------------------------


def test_ir_sequence_xml_exists():
    assert IR_SEQUENCE_XML.is_file()


def test_ir_sequence_xml_is_well_formed():
    tree = ET.parse(IR_SEQUENCE_XML)
    assert tree.getroot().tag == "odoo"


def test_ir_sequence_xml_declares_default_no_gap_sequence():
    tree = ET.parse(IR_SEQUENCE_XML)
    records = [
        record
        for record in tree.getroot().iter("record")
        if record.get("model") == "ir.sequence"
    ]
    assert records, "ir_sequence_data.xml must declare at least one ir.sequence"
    default = next(
        (r for r in records if r.get("id") == "vn_gtgt_invoice_sequence_default"),
        None,
    )
    assert default is not None, "missing fallback record id"

    def field_text(name: str) -> str:
        elem = default.find(f"./field[@name='{name}']")
        assert elem is not None, f"missing field {name!r}"
        return (elem.text or "").strip()

    assert field_text("implementation") == "no_gap", (
        "Vietnamese tax law forbids gaps in invoice numbering; the sequence "
        "must be configured with implementation='no_gap'"
    )
    assert field_text("padding") == "8"
    assert field_text("number_next") == "1"
    assert field_text("number_increment") == "1"


# --- manifest registration ---------------------------------------------------


def _read_manifest() -> dict:
    return ast.literal_eval((ADDON_ROOT / "__manifest__.py").read_text(encoding="utf-8"))


def test_manifest_data_includes_ir_sequence_seed():
    data = _read_manifest().get("data", [])
    assert "data/ir_sequence_data.xml" in data


def test_manifest_data_loads_sequence_after_chart_and_taxes():
    """ir_sequence_data references nothing chart-side today, but the
    convention across the addon is: chart -> taxes -> fiscal positions ->
    sequences. Lock the order so future cross-references stay safe."""
    data = _read_manifest().get("data", [])
    chart_csv = data.index("data/account.account.template.csv")
    fiscal_positions = data.index("data/account_fiscal_position_template_data.xml")
    sequences = data.index("data/ir_sequence_data.xml")
    assert chart_csv < fiscal_positions < sequences


# --- importability of the Odoo model module ---------------------------------


def test_account_move_module_imports_without_odoo():
    """The model file must degrade gracefully when ``odoo`` is unavailable
    so pytest can import the package without booting a registry."""
    from l10n_vn_vat_accounting.models import account_move

    assert account_move.VAT_INVOICE_TYPES == ("out_invoice", "out_refund")
    assert account_move.invoice_sequence is invoice_sequence
