"""Validation tests for the Mau 01/GTGT VAT declaration report.

Covers:
  1. DeclarationPeriod factories — monthly + quarterly + leap-year +
     boundary rejection.
  2. InvoiceLineRecord — direction / rate validation, sale / purchase /
     exempt classification properties.
  3. compute_declaration — every Mau 01/GTGT indicator formula:
       [22] prior carryover passthrough
       [23] sum of purchase bases
       [24] sum of purchase taxes
       [25] = [24] + [22]
       [26] exempt sales only
       [27] = [29] + [30] + [32] + [32a]
       [28] = [31] + [33]
       [29] [30] [31] [32] [32a] [33] segregated by rate
       [34] = [26] + [27]
       [35] = [28]
       [40] = max(0, [35] - [25])
       [43] = max(0, [25] - [35])
  4. Period filtering — out-of-range invoices ignored.
  5. DECLARATION_INDICATORS metadata — codes, order, length.
  6. VatDeclaration helpers — get_line / value / to_dict.
  7. QWeb template + view XML — well-formed + declares expected ids.
  8. Manifest registration — report + view + load order.
  9. Odoo wrapper module imports without an Odoo runtime.
"""

from __future__ import annotations

import ast
import sys
import xml.etree.ElementTree as ET
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

ADDON_NAME = "l10n_vn_vat_accounting"
ADDON_ROOT = Path(__file__).resolve().parent.parent / ADDON_NAME
REPORTS_DIR = ADDON_ROOT / "reports"
VIEWS_DIR = ADDON_ROOT / "views"
REPORT_XML = REPORTS_DIR / "l10n_vn_vat_declaration_template.xml"
VIEWS_XML = VIEWS_DIR / "l10n_vn_vat_declaration_views.xml"

sys.path.insert(0, str(ADDON_ROOT.parent))
from l10n_vn_vat_accounting.models import vat_declaration  # noqa: E402


# --- DeclarationPeriod -------------------------------------------------------


def test_period_monthly_basic():
    period = vat_declaration.DeclarationPeriod.monthly(2024, 3)
    assert period.date_from == date(2024, 3, 1)
    assert period.date_to == date(2024, 3, 31)
    assert period.label == "Thang 03/2024"


def test_period_monthly_february_leap_year():
    period = vat_declaration.DeclarationPeriod.monthly(2024, 2)
    assert period.date_to == date(2024, 2, 29)


def test_period_monthly_february_non_leap_year():
    period = vat_declaration.DeclarationPeriod.monthly(2023, 2)
    assert period.date_to == date(2023, 2, 28)


@pytest.mark.parametrize("bad_month", [0, 13, -1, 100])
def test_period_monthly_rejects_invalid_month(bad_month):
    with pytest.raises(vat_declaration.DeclarationFormatError):
        vat_declaration.DeclarationPeriod.monthly(2024, bad_month)


def test_period_quarterly_q1():
    period = vat_declaration.DeclarationPeriod.quarterly(2024, 1)
    assert period.date_from == date(2024, 1, 1)
    assert period.date_to == date(2024, 3, 31)
    assert period.label == "Quy 1/2024"


def test_period_quarterly_q4():
    period = vat_declaration.DeclarationPeriod.quarterly(2024, 4)
    assert period.date_from == date(2024, 10, 1)
    assert period.date_to == date(2024, 12, 31)


@pytest.mark.parametrize("bad_quarter", [0, 5, -1, 99])
def test_period_quarterly_rejects_invalid_quarter(bad_quarter):
    with pytest.raises(vat_declaration.DeclarationFormatError):
        vat_declaration.DeclarationPeriod.quarterly(2024, bad_quarter)


def test_period_contains_is_inclusive_on_both_ends():
    period = vat_declaration.DeclarationPeriod.monthly(2024, 3)
    assert period.contains(date(2024, 3, 1))
    assert period.contains(date(2024, 3, 31))
    assert not period.contains(date(2024, 2, 29))
    assert not period.contains(date(2024, 4, 1))


# --- InvoiceLineRecord -------------------------------------------------------


@pytest.mark.parametrize("direction", ["sale", "purchase"])
def test_invoice_line_record_accepts_valid_direction(direction):
    record = vat_declaration.InvoiceLineRecord(
        direction=direction,
        tax_rate=10,
        base_amount=Decimal("100"),
        tax_amount=Decimal("10"),
        invoice_date=date(2024, 3, 15),
    )
    assert record.direction == direction


def test_invoice_line_record_rejects_unknown_direction():
    with pytest.raises(vat_declaration.DeclarationFormatError):
        vat_declaration.InvoiceLineRecord(
            direction="refund",
            tax_rate=10,
            base_amount=Decimal("0"),
            tax_amount=Decimal("0"),
            invoice_date=date(2024, 3, 15),
        )


@pytest.mark.parametrize("rate", [0, 5, 8, 10, None])
def test_invoice_line_record_accepts_known_rates(rate):
    record = vat_declaration.InvoiceLineRecord(
        direction="sale",
        tax_rate=rate,
        base_amount=Decimal("100"),
        tax_amount=Decimal("0"),
        invoice_date=date(2024, 3, 15),
    )
    assert record.tax_rate == rate


@pytest.mark.parametrize("bad_rate", [3, 7, 11, 12, -1, 100])
def test_invoice_line_record_rejects_unknown_rate(bad_rate):
    with pytest.raises(vat_declaration.DeclarationFormatError):
        vat_declaration.InvoiceLineRecord(
            direction="sale",
            tax_rate=bad_rate,
            base_amount=Decimal("0"),
            tax_amount=Decimal("0"),
            invoice_date=date(2024, 3, 15),
        )


def test_invoice_line_record_rejects_non_date_invoice_date():
    with pytest.raises(vat_declaration.DeclarationFormatError):
        vat_declaration.InvoiceLineRecord(
            direction="sale",
            tax_rate=10,
            base_amount=Decimal("0"),
            tax_amount=Decimal("0"),
            invoice_date="2024-03-15",  # str, not date
        )


def test_invoice_line_record_classification_properties():
    base_kwargs = dict(
        base_amount=Decimal("100"),
        tax_amount=Decimal("0"),
        invoice_date=date(2024, 3, 15),
    )
    taxable_sale = vat_declaration.InvoiceLineRecord(
        direction="sale", tax_rate=10, **base_kwargs
    )
    exempt_sale = vat_declaration.InvoiceLineRecord(
        direction="sale", tax_rate=None, **base_kwargs
    )
    purchase = vat_declaration.InvoiceLineRecord(
        direction="purchase", tax_rate=10, **base_kwargs
    )

    assert taxable_sale.is_taxable_sale is True
    assert taxable_sale.is_exempt_sale is False
    assert taxable_sale.is_purchase is False

    assert exempt_sale.is_taxable_sale is False
    assert exempt_sale.is_exempt_sale is True
    assert exempt_sale.is_purchase is False

    assert purchase.is_taxable_sale is False
    assert purchase.is_exempt_sale is False
    assert purchase.is_purchase is True


# --- compute_declaration helpers --------------------------------------------


PERIOD = vat_declaration.DeclarationPeriod.monthly(2024, 3)


def _line(direction, rate, base, tax, day=15):
    return vat_declaration.InvoiceLineRecord(
        direction=direction,
        tax_rate=rate,
        base_amount=Decimal(str(base)),
        tax_amount=Decimal(str(tax)),
        invoice_date=date(2024, 3, day),
    )


def test_compute_declaration_empty_input_zeros_every_indicator():
    decl = vat_declaration.compute_declaration([], PERIOD)
    for code in vat_declaration.DECLARATION_INDICATOR_CODES:
        assert decl.value(code) == Decimal("0"), code


def test_compute_declaration_22_reflects_prior_carryover():
    decl = vat_declaration.compute_declaration(
        [], PERIOD, prior_carryover=Decimal("500")
    )
    assert decl.value("22") == Decimal("500")


def test_compute_declaration_25_equals_24_plus_22():
    records = [
        _line("purchase", 10, 1000, 100),
        _line("purchase", 5, 2000, 100),
    ]
    decl = vat_declaration.compute_declaration(
        records, PERIOD, prior_carryover=Decimal("50")
    )
    assert decl.value("24") == Decimal("200")
    assert decl.value("22") == Decimal("50")
    assert decl.value("25") == Decimal("250")


def test_compute_declaration_23_sums_purchase_bases():
    records = [
        _line("purchase", 10, 1000, 100),
        _line("purchase", 5, 200, 10),
        _line("sale", 10, 9999, 999),  # ignored
    ]
    decl = vat_declaration.compute_declaration(records, PERIOD)
    assert decl.value("23") == Decimal("1200")


def test_compute_declaration_26_counts_only_exempt_sales():
    records = [
        _line("sale", None, 1000, 0),
        _line("sale", None, 250, 0),
        _line("sale", 10, 500, 50),  # taxable — must not appear in [26]
        _line("purchase", None, 999, 0),  # purchase — must not appear in [26]
    ]
    decl = vat_declaration.compute_declaration(records, PERIOD)
    assert decl.value("26") == Decimal("1250")


def test_compute_declaration_segregates_sale_base_by_rate():
    records = [
        _line("sale", 0, 100, 0),
        _line("sale", 5, 200, 10),
        _line("sale", 8, 300, 24),
        _line("sale", 10, 400, 40),
    ]
    decl = vat_declaration.compute_declaration(records, PERIOD)
    assert decl.value("29") == Decimal("100")
    assert decl.value("30") == Decimal("200")
    assert decl.value("32a") == Decimal("300")
    assert decl.value("32") == Decimal("400")


def test_compute_declaration_segregates_sale_tax_by_rate():
    records = [
        _line("sale", 5, 100, 5),
        _line("sale", 5, 200, 10),
        _line("sale", 8, 300, 24),
        _line("sale", 10, 400, 40),
    ]
    decl = vat_declaration.compute_declaration(records, PERIOD)
    assert decl.value("31") == Decimal("15")
    assert decl.value("33") == Decimal("64")


def test_compute_declaration_27_is_sum_of_taxable_sale_bases():
    records = [
        _line("sale", 0, 100, 0),
        _line("sale", 5, 200, 10),
        _line("sale", 8, 300, 24),
        _line("sale", 10, 400, 40),
        _line("sale", None, 9999, 0),  # exempt — not in [27]
    ]
    decl = vat_declaration.compute_declaration(records, PERIOD)
    assert decl.value("27") == Decimal("1000")
    assert decl.value("27") == (
        decl.value("29") + decl.value("30") + decl.value("32") + decl.value("32a")
    )


def test_compute_declaration_28_is_sum_of_31_and_33():
    records = [
        _line("sale", 5, 100, 5),
        _line("sale", 8, 100, 8),
        _line("sale", 10, 100, 10),
    ]
    decl = vat_declaration.compute_declaration(records, PERIOD)
    assert decl.value("28") == decl.value("31") + decl.value("33")
    assert decl.value("28") == Decimal("23")


def test_compute_declaration_34_is_sum_of_26_and_27():
    records = [
        _line("sale", None, 100, 0),
        _line("sale", 10, 200, 20),
        _line("sale", 5, 300, 15),
    ]
    decl = vat_declaration.compute_declaration(records, PERIOD)
    assert decl.value("34") == decl.value("26") + decl.value("27")
    assert decl.value("34") == Decimal("600")


def test_compute_declaration_35_aliases_28():
    records = [
        _line("sale", 10, 100, 10),
        _line("sale", 5, 200, 10),
    ]
    decl = vat_declaration.compute_declaration(records, PERIOD)
    assert decl.value("35") == decl.value("28")


def test_compute_declaration_40_is_positive_when_output_exceeds_deductible():
    records = [
        _line("sale", 10, 1000, 100),
        _line("purchase", 10, 100, 10),
    ]
    decl = vat_declaration.compute_declaration(records, PERIOD)
    assert decl.value("40") == Decimal("90")
    assert decl.value("43") == Decimal("0")


def test_compute_declaration_43_is_positive_when_deductible_exceeds_output():
    records = [
        _line("sale", 10, 100, 10),
        _line("purchase", 10, 1000, 100),
    ]
    decl = vat_declaration.compute_declaration(records, PERIOD)
    assert decl.value("40") == Decimal("0")
    assert decl.value("43") == Decimal("90")


def test_compute_declaration_40_is_zero_when_output_equals_deductible():
    records = [
        _line("sale", 10, 100, 10),
        _line("purchase", 10, 100, 10),
    ]
    decl = vat_declaration.compute_declaration(records, PERIOD)
    assert decl.value("40") == Decimal("0")
    assert decl.value("43") == Decimal("0")


def test_compute_declaration_prior_carryover_consumed_by_payable():
    records = [
        _line("sale", 10, 1000, 100),  # output 100
    ]
    decl = vat_declaration.compute_declaration(
        records, PERIOD, prior_carryover=Decimal("30")
    )
    # deductible = 0 (no purchases) + 30 prior = 30 → payable = 100-30 = 70
    assert decl.value("25") == Decimal("30")
    assert decl.value("40") == Decimal("70")
    assert decl.value("43") == Decimal("0")


def test_compute_declaration_filters_out_records_outside_period():
    records = [
        vat_declaration.InvoiceLineRecord(
            direction="sale",
            tax_rate=10,
            base_amount=Decimal("100"),
            tax_amount=Decimal("10"),
            invoice_date=date(2024, 2, 28),  # outside March
        ),
        vat_declaration.InvoiceLineRecord(
            direction="sale",
            tax_rate=10,
            base_amount=Decimal("200"),
            tax_amount=Decimal("20"),
            invoice_date=date(2024, 4, 1),  # outside March
        ),
        _line("sale", 10, 300, 30, day=15),  # inside March
    ]
    decl = vat_declaration.compute_declaration(records, PERIOD)
    assert decl.value("32") == Decimal("300")
    assert decl.value("33") == Decimal("30")


def test_compute_declaration_rejects_negative_prior_carryover():
    with pytest.raises(vat_declaration.DeclarationFormatError):
        vat_declaration.compute_declaration(
            [], PERIOD, prior_carryover=Decimal("-1")
        )


def test_compute_declaration_accepts_int_prior_carryover():
    decl = vat_declaration.compute_declaration([], PERIOD, prior_carryover=42)
    assert decl.value("22") == Decimal("42")


# --- DECLARATION_INDICATORS metadata ----------------------------------------


def test_indicator_codes_match_mau_01_gtgt_form():
    expected = (
        "22", "23", "24", "25", "26", "27", "28",
        "29", "30", "31", "32", "32a", "33",
        "34", "35", "40", "43",
    )
    assert vat_declaration.DECLARATION_INDICATOR_CODES == expected


def test_indicators_have_seventeen_rows():
    assert len(vat_declaration.DECLARATION_INDICATORS) == 17


def test_each_indicator_entry_is_code_label_pair():
    for entry in vat_declaration.DECLARATION_INDICATORS:
        assert isinstance(entry, tuple)
        assert len(entry) == 2
        code, label = entry
        assert isinstance(code, str) and code
        assert isinstance(label, str) and label


# --- VatDeclaration accessors -----------------------------------------------


def test_vat_declaration_to_dict_round_trip():
    decl = vat_declaration.compute_declaration(
        [_line("sale", 10, 100, 10)], PERIOD
    )
    values = decl.to_dict()
    assert set(values.keys()) == set(vat_declaration.DECLARATION_INDICATOR_CODES)
    assert values["32"] == Decimal("100")


def test_vat_declaration_get_line_raises_on_unknown():
    decl = vat_declaration.compute_declaration([], PERIOD)
    with pytest.raises(KeyError):
        decl.get_line("99")


def test_vat_declaration_lines_follow_canonical_order():
    decl = vat_declaration.compute_declaration([], PERIOD)
    codes = tuple(line.code for line in decl.lines)
    assert codes == vat_declaration.DECLARATION_INDICATOR_CODES


def test_vat_declaration_is_frozen():
    decl = vat_declaration.compute_declaration([], PERIOD)
    with pytest.raises(Exception):
        decl.lines = ()  # frozen dataclass


# --- Odoo wrapper module -----------------------------------------------------


def test_wrapper_module_imports_without_odoo():
    from l10n_vn_vat_accounting.models import l10n_vn_vat_declaration

    assert l10n_vn_vat_declaration.vat_declaration is vat_declaration
    assert l10n_vn_vat_declaration.PERIOD_MODES == (
        l10n_vn_vat_declaration.PERIOD_MODE_MONTH,
        l10n_vn_vat_declaration.PERIOD_MODE_QUARTER,
    )


def test_wrapper_build_period_monthly():
    from l10n_vn_vat_accounting.models import l10n_vn_vat_declaration

    period = l10n_vn_vat_declaration.build_period("month", 2024, 7)
    assert period.label == "Thang 07/2024"


def test_wrapper_build_period_quarterly():
    from l10n_vn_vat_accounting.models import l10n_vn_vat_declaration

    period = l10n_vn_vat_declaration.build_period("quarter", 2024, 2)
    assert period.label == "Quy 2/2024"


def test_wrapper_build_period_rejects_bad_mode():
    from l10n_vn_vat_accounting.models import l10n_vn_vat_declaration

    with pytest.raises(vat_declaration.DeclarationFormatError):
        l10n_vn_vat_declaration.build_period("annual", 2024, 1)


def test_wrapper_declares_sale_and_purchase_move_types():
    from l10n_vn_vat_accounting.models import l10n_vn_vat_declaration

    assert "out_invoice" in l10n_vn_vat_declaration.SALE_MOVE_TYPES
    assert "out_refund" in l10n_vn_vat_declaration.SALE_MOVE_TYPES
    assert "in_invoice" in l10n_vn_vat_declaration.PURCHASE_MOVE_TYPES
    assert "in_refund" in l10n_vn_vat_declaration.PURCHASE_MOVE_TYPES


def test_models_init_registers_vat_declaration_modules():
    init_text = (ADDON_ROOT / "models" / "__init__.py").read_text(encoding="utf-8")
    assert "from . import vat_declaration" in init_text
    assert "from . import l10n_vn_vat_declaration" in init_text


# --- QWeb report template XML ------------------------------------------------


def test_report_xml_exists():
    assert REPORT_XML.is_file()


def test_report_xml_is_well_formed():
    tree = ET.parse(REPORT_XML)
    assert tree.getroot().tag == "odoo"


def test_report_xml_declares_ir_actions_report_record():
    tree = ET.parse(REPORT_XML)
    records = [
        record for record in tree.getroot().iter("record")
        if record.get("model") == "ir.actions.report"
    ]
    assert records, "report XML must declare ir.actions.report"
    action = next(
        (r for r in records
         if r.get("id") == "action_report_l10n_vn_vat_declaration"),
        None,
    )
    assert action is not None, "missing action_report_l10n_vn_vat_declaration"


def test_report_xml_declares_qweb_template():
    tree = ET.parse(REPORT_XML)
    template = next(
        (t for t in tree.getroot().iter("template")
         if t.get("id") == "report_l10n_vn_vat_declaration_document"),
        None,
    )
    assert template is not None, "missing QWeb template id"


def test_report_template_mentions_every_indicator_code():
    text = REPORT_XML.read_text(encoding="utf-8")
    for code in vat_declaration.DECLARATION_INDICATOR_CODES:
        assert f"[{code}]" in text, f"QWeb template missing indicator [{code}]"


# --- form view XML -----------------------------------------------------------


def test_views_xml_exists():
    assert VIEWS_XML.is_file()


def test_views_xml_is_well_formed():
    tree = ET.parse(VIEWS_XML)
    assert tree.getroot().tag == "odoo"


def test_views_xml_declares_form_view_for_wizard_model():
    tree = ET.parse(VIEWS_XML)
    form_view = next(
        (r for r in tree.getroot().iter("record")
         if r.get("model") == "ir.ui.view"
         and r.get("id") == "view_l10n_vn_vat_declaration_form"),
        None,
    )
    assert form_view is not None
    model_field = form_view.find("./field[@name='model']")
    assert model_field is not None
    assert (model_field.text or "").strip() == "l10n.vn.vat.declaration"


def test_views_xml_declares_action_window():
    tree = ET.parse(VIEWS_XML)
    action = next(
        (r for r in tree.getroot().iter("record")
         if r.get("model") == "ir.actions.act_window"
         and r.get("id") == "action_l10n_vn_vat_declaration"),
        None,
    )
    assert action is not None


def test_views_xml_declares_menuitem_under_finance_reports():
    tree = ET.parse(VIEWS_XML)
    menus = [m for m in tree.getroot().iter("menuitem")]
    assert menus, "views XML must register at least one menuitem"
    menu = next(
        (m for m in menus if m.get("id") == "menu_l10n_vn_vat_declaration"),
        None,
    )
    assert menu is not None
    assert menu.get("parent") == "account.menu_finance_reports"


# --- manifest ----------------------------------------------------------------


def _read_manifest() -> dict:
    return ast.literal_eval(
        (ADDON_ROOT / "__manifest__.py").read_text(encoding="utf-8")
    )


def test_manifest_registers_report_template():
    data = _read_manifest().get("data", [])
    assert "reports/l10n_vn_vat_declaration_template.xml" in data


def test_manifest_registers_form_view():
    data = _read_manifest().get("data", [])
    assert "views/l10n_vn_vat_declaration_views.xml" in data


def test_manifest_loads_views_after_sequences():
    """Views reference the declaration model and report action; load
    them last so all upstream data files (chart, taxes, fiscal
    positions, sequences) are already in the registry."""
    data = _read_manifest().get("data", [])
    sequences = data.index("data/ir_sequence_data.xml")
    report = data.index("reports/l10n_vn_vat_declaration_template.xml")
    views = data.index("views/l10n_vn_vat_declaration_views.xml")
    assert sequences < report < views
