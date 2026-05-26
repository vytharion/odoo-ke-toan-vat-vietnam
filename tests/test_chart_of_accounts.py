"""Validation tests for the Thong tu 200 chart of accounts seed."""

from __future__ import annotations

import ast
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ADDON_NAME = "l10n_vn_vat_accounting"
ADDON_ROOT = Path(__file__).resolve().parent.parent / ADDON_NAME
DATA_DIR = ADDON_ROOT / "data"
CSV_PATH = DATA_DIR / "account.account.template.csv"
CHART_XML_PATH = DATA_DIR / "account_chart_template_data.xml"

sys.path.insert(0, str(ADDON_ROOT.parent))
from l10n_vn_vat_accounting.models import chart_loader  # noqa: E402


REQUIRED_TT200_CODES = {
    "111": ("Tien mat", "asset_cash"),
    "112": ("Tien gui Ngan hang", "asset_cash"),
    "131": ("Phai thu cua khach hang", "asset_receivable"),
    "133": ("Thue GTGT duoc khau tru", "asset_current"),
    "152": ("Nguyen lieu, vat lieu", "asset_current"),
    "156": ("Hang hoa", "asset_current"),
    "211": ("Tai san co dinh huu hinh", "asset_fixed"),
    "214": ("Hao mon tai san co dinh", "asset_fixed"),
    "331": ("Phai tra cho nguoi ban", "liability_payable"),
    "333": ("Thue va cac khoan phai nop Nha nuoc", "liability_current"),
    "3331": ("Thue gia tri gia tang phai nop", "liability_current"),
    "33311": ("Thue GTGT dau ra", "liability_current"),
    "33312": ("Thue GTGT hang nhap khau", "liability_current"),
    "411": ("Von dau tu cua chu so huu", "equity"),
    "421": ("Loi nhuan sau thue chua phan phoi", "equity_unaffected"),
    "511": ("Doanh thu ban hang va cung cap dich vu", "income"),
    "632": ("Gia von hang ban", "expense_direct_cost"),
    "642": ("Chi phi quan ly doanh nghiep", "expense"),
    "711": ("Thu nhap khac", "income_other"),
    "911": ("Xac dinh ket qua kinh doanh", "equity_unaffected"),
    "007": ("Ngoai te cac loai", "off_balance"),
}


@pytest.fixture(scope="module")
def templates() -> list[chart_loader.AccountTemplate]:
    return chart_loader.load_account_templates()


def test_csv_seed_file_exists():
    assert CSV_PATH.is_file(), f"missing Thong tu 200 seed CSV: {CSV_PATH}"


def test_chart_template_xml_exists():
    assert CHART_XML_PATH.is_file(), f"missing chart template XML: {CHART_XML_PATH}"


def test_loader_returns_account_templates(templates):
    assert templates, "Thong tu 200 chart must seed at least one account"
    for template in templates:
        assert isinstance(template, chart_loader.AccountTemplate)


def test_no_duplicate_codes(templates):
    codes = [t.code for t in templates]
    assert len(codes) == len(set(codes)), "duplicate account codes detected"


def test_no_duplicate_xml_ids(templates):
    xml_ids = [t.xml_id for t in templates]
    assert len(xml_ids) == len(set(xml_ids)), "duplicate xml_ids detected"


def test_every_account_type_is_valid_odoo16_enum(templates):
    for template in templates:
        assert template.account_type in chart_loader.VALID_ACCOUNT_TYPES, (
            f"account {template.code}: invalid type {template.account_type!r} "
            f"(must be one of Odoo 16 account.account account_type values)"
        )


def test_every_code_is_numeric_and_well_sized(templates):
    for template in templates:
        assert template.code.isdigit(), (
            f"account code {template.code!r} must be all-digits per TT 200"
        )
        assert 3 <= len(template.code) <= 5, (
            f"account code {template.code!r}: TT 200 uses 3-5 digit codes"
        )


def test_every_code_belongs_to_known_tt200_class(templates):
    for template in templates:
        assert template.tt200_class in chart_loader.TT200_CLASS_LABELS, (
            f"account {template.code} has unknown TT 200 class prefix "
            f"{template.tt200_class!r}"
        )


def test_every_name_is_non_empty(templates):
    for template in templates:
        assert template.name, f"account {template.code} has empty name"


def test_all_rows_link_to_vn_chart_template(templates):
    expected = chart_loader.CHART_TEMPLATE_XML_ID
    for template in templates:
        assert template.chart_template_id == expected, (
            f"account {template.code}: chart_template_id={template.chart_template_id!r} "
            f"(expected {expected!r})"
        )


@pytest.mark.parametrize("code,expected", sorted(REQUIRED_TT200_CODES.items()))
def test_required_tt200_account_present(templates, code, expected):
    expected_name, expected_type = expected
    template = chart_loader.find_by_code(templates, code)
    assert template.name == expected_name, (
        f"account {code}: name={template.name!r} (expected {expected_name!r})"
    )
    assert template.account_type == expected_type, (
        f"account {code}: type={template.account_type!r} (expected {expected_type!r})"
    )


def test_vat_input_account_is_asset_current(templates):
    """133 Thue GTGT duoc khau tru must be an asset so it nets against output VAT."""
    vat_input = chart_loader.find_by_code(templates, "133")
    assert vat_input.account_type == "asset_current"


def test_vat_output_account_is_liability_current(templates):
    """33311 Thue GTGT dau ra accumulates as a current liability owed to the GDT."""
    vat_output = chart_loader.find_by_code(templates, "33311")
    assert vat_output.account_type == "liability_current"


def test_receivable_and_payable_are_reconcilable(templates):
    for code in ("131", "136", "331", "334", "336"):
        template = chart_loader.find_by_code(templates, code)
        assert template.reconcile is True, (
            f"account {code} ({template.name}) must be reconcilable"
        )


def test_off_balance_class_zero_is_present(templates):
    off_balance = [t for t in templates if t.tt200_class == "0"]
    assert off_balance, "TT 200 requires class-0 off-balance accounts"
    for template in off_balance:
        assert template.account_type == "off_balance"


def test_all_tt200_top_level_classes_represented(templates):
    classes_seen = {t.tt200_class for t in templates}
    expected_classes = {"1", "2", "3", "4", "5", "6", "7", "8", "9", "0"}
    missing = expected_classes - classes_seen
    assert not missing, f"missing TT 200 account classes: {sorted(missing)}"


def test_chart_xml_is_well_formed():
    tree = ET.parse(CHART_XML_PATH)
    root = tree.getroot()
    assert root.tag == "odoo"
    records = root.findall(".//record[@model='account.chart.template']")
    assert records, "chart template XML must define at least one account.chart.template record"


def test_chart_xml_declares_vnd_currency():
    tree = ET.parse(CHART_XML_PATH)
    root = tree.getroot()
    chart = root.find(".//record[@id='vn_chart_template_tt200']")
    assert chart is not None
    currency = chart.find("./field[@name='currency_id']")
    assert currency is not None
    assert currency.get("ref") == "base.VND", "Thong tu 200 chart must use VND"


def test_chart_xml_assigns_property_defaults():
    tree = ET.parse(CHART_XML_PATH)
    root = tree.getroot()
    chart = root.find(".//record[@id='vn_chart_template_tt200']")
    assert chart is not None
    expected_refs = {
        "property_account_receivable_id": "vn_tt200_131",
        "property_account_payable_id": "vn_tt200_331",
        "property_account_expense_categ_id": "vn_tt200_632",
        "property_account_income_categ_id": "vn_tt200_511",
    }
    for field_name, ref in expected_refs.items():
        field = chart.find(f"./field[@name='{field_name}']")
        assert field is not None, f"chart XML missing property {field_name}"
        assert field.get("ref") == ref, (
            f"{field_name} must point to {ref}, got {field.get('ref')!r}"
        )


def test_manifest_data_includes_chart_files():
    manifest = ast.literal_eval((ADDON_ROOT / "__manifest__.py").read_text(encoding="utf-8"))
    data = manifest.get("data", [])
    assert "data/account_chart_template_data.xml" in data
    assert "data/account.account.template.csv" in data


def test_manifest_data_order_loads_xml_before_csv():
    """Odoo resolves CSV xml_id refs against records loaded earlier; the
    chart template record must exist before any CSV row references it."""
    manifest = ast.literal_eval((ADDON_ROOT / "__manifest__.py").read_text(encoding="utf-8"))
    data = manifest.get("data", [])
    xml_index = data.index("data/account_chart_template_data.xml")
    csv_index = data.index("data/account.account.template.csv")
    assert xml_index < csv_index, "chart template XML must load before account CSV"
