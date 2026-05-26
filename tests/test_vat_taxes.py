"""Validation tests for the Vietnamese VAT tax seed.

Covers four layers:
  1. Tax groups (4 groups: 0%, 5%, 8%, 10%)
  2. Tax templates (4 rates x 2 type_tax_use = 8 records) bound to the
     correct chart-of-accounts entries (33311 for output, 1331 for input).
  3. Fiscal position templates + their tax mapping records (Export,
     VAT 10% -> 8% reduction).
  4. Manifest data-file ordering: tax groups load before taxes; taxes
     load before fiscal positions; chart of accounts loads before all
     of them (since taxes reference 33311 / 1331 via ``ref()``).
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

TAX_GROUPS_XML = DATA_DIR / "account_tax_group_data.xml"
TAXES_XML = DATA_DIR / "account_tax_template_data.xml"
FISCAL_POSITIONS_XML = DATA_DIR / "account_fiscal_position_template_data.xml"

sys.path.insert(0, str(ADDON_ROOT.parent))
from l10n_vn_vat_accounting.models import tax_loader  # noqa: E402


EXPECTED_TAX_GROUPS = {
    "vn_tax_group_vat_0": "VAT 0%",
    "vn_tax_group_vat_5": "VAT 5%",
    "vn_tax_group_vat_8": "VAT 8%",
    "vn_tax_group_vat_10": "VAT 10%",
}


EXPECTED_SALE_TAXES = {
    "vn_vat_sale_0": (0.0, "vn_tax_group_vat_0"),
    "vn_vat_sale_5": (5.0, "vn_tax_group_vat_5"),
    "vn_vat_sale_8": (8.0, "vn_tax_group_vat_8"),
    "vn_vat_sale_10": (10.0, "vn_tax_group_vat_10"),
}


EXPECTED_PURCHASE_TAXES = {
    "vn_vat_purchase_0": (0.0, "vn_tax_group_vat_0"),
    "vn_vat_purchase_5": (5.0, "vn_tax_group_vat_5"),
    "vn_vat_purchase_8": (8.0, "vn_tax_group_vat_8"),
    "vn_vat_purchase_10": (10.0, "vn_tax_group_vat_10"),
}


@pytest.fixture(scope="module")
def groups() -> list[tax_loader.VatTaxGroup]:
    return tax_loader.load_tax_groups()


@pytest.fixture(scope="module")
def taxes() -> list[tax_loader.VatTax]:
    return tax_loader.load_taxes()


@pytest.fixture(scope="module")
def fiscal_positions() -> list[tax_loader.VatFiscalPosition]:
    return tax_loader.load_fiscal_positions()


def test_tax_group_xml_exists():
    assert TAX_GROUPS_XML.is_file()


def test_tax_template_xml_exists():
    assert TAXES_XML.is_file()


def test_fiscal_position_xml_exists():
    assert FISCAL_POSITIONS_XML.is_file()


def test_all_xml_files_are_well_formed():
    for path in (TAX_GROUPS_XML, TAXES_XML, FISCAL_POSITIONS_XML):
        tree = ET.parse(path)
        assert tree.getroot().tag == "odoo"


def test_loader_returns_four_tax_groups(groups):
    assert len(groups) == 4


def test_tax_groups_match_expected_names(groups):
    actual = {g.xml_id: g.name for g in groups}
    assert actual == EXPECTED_TAX_GROUPS


def test_tax_group_sequences_are_unique_and_ordered(groups):
    sequences = [g.sequence for g in groups]
    assert len(sequences) == len(set(sequences)), "tax-group sequences must be unique"
    assert sequences == sorted(sequences), "tax groups should be declared in sequence order"


def test_loader_returns_eight_taxes(taxes):
    assert len(taxes) == 8, "expected 4 sale + 4 purchase VAT tax templates"


@pytest.mark.parametrize("xml_id,expected", sorted(EXPECTED_SALE_TAXES.items()))
def test_each_sale_tax_has_correct_rate_and_group(taxes, xml_id, expected):
    expected_amount, expected_group = expected
    tax = tax_loader.find_tax_by_xml_id(taxes, xml_id)
    assert tax.type_tax_use == "sale"
    assert tax.amount == expected_amount
    assert tax.tax_group_xml_id == expected_group


@pytest.mark.parametrize("xml_id,expected", sorted(EXPECTED_PURCHASE_TAXES.items()))
def test_each_purchase_tax_has_correct_rate_and_group(taxes, xml_id, expected):
    expected_amount, expected_group = expected
    tax = tax_loader.find_tax_by_xml_id(taxes, xml_id)
    assert tax.type_tax_use == "purchase"
    assert tax.amount == expected_amount
    assert tax.tax_group_xml_id == expected_group


def test_every_tax_uses_percent_amount_type(taxes):
    for tax in taxes:
        assert tax.amount_type == "percent", (
            f"tax {tax.xml_id}: VAT must be percent-based, got {tax.amount_type!r}"
        )


def test_every_tax_links_to_vn_chart_template(taxes):
    for tax in taxes:
        assert tax.chart_template_xml_id == tax_loader.CHART_TEMPLATE_XML_ID, (
            f"tax {tax.xml_id} not bound to Thong tu 200 chart template"
        )


def test_sale_taxes_post_to_output_vat_account(taxes):
    for xml_id in EXPECTED_SALE_TAXES:
        tax = tax_loader.find_tax_by_xml_id(taxes, xml_id)
        assert tax.vat_account_xml_id == tax_loader.VAT_OUTPUT_ACCOUNT_XML_ID, (
            f"sale tax {xml_id} must post to {tax_loader.VAT_OUTPUT_ACCOUNT_XML_ID}, "
            f"got {tax.vat_account_xml_id!r}"
        )


def test_purchase_taxes_post_to_input_vat_account(taxes):
    for xml_id in EXPECTED_PURCHASE_TAXES:
        tax = tax_loader.find_tax_by_xml_id(taxes, xml_id)
        assert tax.vat_account_xml_id == tax_loader.VAT_INPUT_ACCOUNT_XML_ID, (
            f"purchase tax {xml_id} must post to {tax_loader.VAT_INPUT_ACCOUNT_XML_ID}, "
            f"got {tax.vat_account_xml_id!r}"
        )


def test_every_tax_has_invoice_and_refund_repartition_lines(taxes):
    for tax in taxes:
        assert tax.invoice_repartition_lines, (
            f"tax {tax.xml_id} missing invoice_repartition_line_ids"
        )
        assert tax.refund_repartition_lines, (
            f"tax {tax.xml_id} missing refund_repartition_line_ids"
        )


def test_repartition_lines_contain_one_base_and_one_tax(taxes):
    for tax in taxes:
        for lines in (tax.invoice_repartition_lines, tax.refund_repartition_lines):
            types = [line.repartition_type for line in lines]
            assert types.count("base") == 1, f"{tax.xml_id} must have exactly one base line"
            assert types.count("tax") == 1, f"{tax.xml_id} must have exactly one tax line"


def test_invoice_and_refund_routes_match(taxes):
    """Invoice + refund must hit the SAME VAT account so the regulatory
    netting (output VAT - reversed output VAT) lands on the same GL row."""
    for tax in taxes:
        invoice_tax = next(
            line for line in tax.invoice_repartition_lines if line.repartition_type == "tax"
        )
        refund_tax = next(
            line for line in tax.refund_repartition_lines if line.repartition_type == "tax"
        )
        assert invoice_tax.account_xml_id == refund_tax.account_xml_id, (
            f"tax {tax.xml_id} invoice account {invoice_tax.account_xml_id!r} "
            f"differs from refund account {refund_tax.account_xml_id!r}"
        )


def test_referenced_accounts_exist_in_chart_csv(taxes):
    from l10n_vn_vat_accounting.models import chart_loader

    chart_accounts = chart_loader.load_account_templates()
    xml_ids_in_chart = {f"{template.chart_template_id.split('.')[0]}.{template.xml_id}" if "." in template.xml_id else template.xml_id for template in chart_accounts}
    chart_xml_ids = {t.xml_id for t in chart_accounts}
    for tax in taxes:
        for line in tax.invoice_repartition_lines + tax.refund_repartition_lines:
            if line.account_xml_id is None:
                continue
            assert line.account_xml_id in chart_xml_ids, (
                f"tax {tax.xml_id} references account {line.account_xml_id!r} "
                f"which is not in the Thong tu 200 chart CSV"
            )


def test_tax_groups_referenced_by_taxes_exist(taxes, groups):
    group_ids = {g.xml_id for g in groups}
    for tax in taxes:
        assert tax.tax_group_xml_id in group_ids, (
            f"tax {tax.xml_id} references unknown tax group {tax.tax_group_xml_id!r}"
        )


def test_fiscal_positions_include_export_and_reduction(fiscal_positions):
    xml_ids = {fp.xml_id for fp in fiscal_positions}
    assert "vn_fp_export" in xml_ids
    assert "vn_fp_vat_reduction_8" in xml_ids


def test_export_fiscal_position_remaps_all_sale_taxes_to_zero(fiscal_positions, taxes):
    export = tax_loader.find_fiscal_position_by_xml_id(fiscal_positions, "vn_fp_export")
    sale_taxable = ["vn_vat_sale_5", "vn_vat_sale_8", "vn_vat_sale_10"]
    for src in sale_taxable:
        mapping = export.mapping_for(src)
        assert mapping is not None, f"export fiscal position missing mapping for {src}"
        assert mapping.dest_tax_xml_id == "vn_vat_sale_0", (
            f"export must rewrite {src} to vn_vat_sale_0, got {mapping.dest_tax_xml_id!r}"
        )


def test_export_fiscal_position_remaps_all_purchase_taxes_to_zero(fiscal_positions):
    export = tax_loader.find_fiscal_position_by_xml_id(fiscal_positions, "vn_fp_export")
    purchase_taxable = ["vn_vat_purchase_5", "vn_vat_purchase_8", "vn_vat_purchase_10"]
    for src in purchase_taxable:
        mapping = export.mapping_for(src)
        assert mapping is not None, f"export fiscal position missing mapping for {src}"
        assert mapping.dest_tax_xml_id == "vn_vat_purchase_0", (
            f"export must rewrite {src} to vn_vat_purchase_0, got {mapping.dest_tax_xml_id!r}"
        )


def test_vat_reduction_position_remaps_10_to_8(fiscal_positions):
    reduction = tax_loader.find_fiscal_position_by_xml_id(
        fiscal_positions, "vn_fp_vat_reduction_8"
    )
    sale_mapping = reduction.mapping_for("vn_vat_sale_10")
    assert sale_mapping is not None
    assert sale_mapping.dest_tax_xml_id == "vn_vat_sale_8"

    purchase_mapping = reduction.mapping_for("vn_vat_purchase_10")
    assert purchase_mapping is not None
    assert purchase_mapping.dest_tax_xml_id == "vn_vat_purchase_8"


def test_vat_reduction_position_only_touches_ten_percent(fiscal_positions):
    """Nghi quyet 43/2022 only reduces 10% to 8% — leave 5% and 0% alone."""
    reduction = tax_loader.find_fiscal_position_by_xml_id(
        fiscal_positions, "vn_fp_vat_reduction_8"
    )
    source_taxes = {m.src_tax_xml_id for m in reduction.tax_mappings}
    assert source_taxes == {"vn_vat_sale_10", "vn_vat_purchase_10"}, (
        f"VAT-reduction position must only map the 10% taxes, got {source_taxes!r}"
    )


def test_every_fiscal_position_links_to_vn_chart_template():
    tree = ET.parse(FISCAL_POSITIONS_XML)
    root = tree.getroot()
    for record in root.iter("record"):
        if record.get("model") != "account.fiscal.position.template":
            continue
        chart = record.find("./field[@name='chart_template_id']")
        assert chart is not None, (
            f"fiscal position {record.get('id')!r} missing chart_template_id"
        )
        assert chart.get("ref") == tax_loader.CHART_TEMPLATE_XML_ID


def test_manifest_data_lists_new_seed_files():
    manifest = ast.literal_eval((ADDON_ROOT / "__manifest__.py").read_text(encoding="utf-8"))
    data = manifest.get("data", [])
    for required in (
        "data/account_tax_group_data.xml",
        "data/account_tax_template_data.xml",
        "data/account_fiscal_position_template_data.xml",
    ):
        assert required in data, f"manifest data missing {required!r}"


def test_manifest_data_loads_chart_before_taxes():
    manifest = ast.literal_eval((ADDON_ROOT / "__manifest__.py").read_text(encoding="utf-8"))
    data = manifest.get("data", [])
    chart_csv = data.index("data/account.account.template.csv")
    tax_groups = data.index("data/account_tax_group_data.xml")
    tax_templates = data.index("data/account_tax_template_data.xml")
    fiscal_positions = data.index("data/account_fiscal_position_template_data.xml")
    assert chart_csv < tax_groups < tax_templates < fiscal_positions, (
        "data files must load in order: chart CSV -> tax groups -> taxes -> fiscal positions"
    )
