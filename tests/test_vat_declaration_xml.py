"""Validation tests for the HTKK XML export, security rules, and demo data.

The XML envelope produced by :mod:`vat_declaration_xml` is what the
accountant uploads to the General Department of Taxation's HTKK
desktop client / iHTKK web portal, so it has to be a stable, parseable
document carrying every Mau 01/GTGT indicator under the expected
``ctNN`` tag names. The security CSV separates junior accountants from
managers, and the demo XML preloads partners and a draft declaration
so reviewers can exercise the workflow on a fresh install.
"""

from __future__ import annotations

import ast
import csv
import sys
import xml.etree.ElementTree as ET
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

ADDON_NAME = "l10n_vn_vat_accounting"
ADDON_ROOT = Path(__file__).resolve().parent.parent / ADDON_NAME
SECURITY_DIR = ADDON_ROOT / "security"
DEMO_DIR = ADDON_ROOT / "demo"
ACCESS_CSV = SECURITY_DIR / "ir.model.access.csv"
SECURITY_XML = SECURITY_DIR / "l10n_vn_vat_security.xml"
DEMO_XML = DEMO_DIR / "l10n_vn_vat_demo.xml"

sys.path.insert(0, str(ADDON_ROOT.parent))
from l10n_vn_vat_accounting.models import vat_declaration  # noqa: E402
from l10n_vn_vat_accounting.models import vat_declaration_xml  # noqa: E402


PERIOD_MONTHLY = vat_declaration.DeclarationPeriod.monthly(2024, 3)
PERIOD_QUARTERLY = vat_declaration.DeclarationPeriod.quarterly(2024, 1)


def _line(direction, rate, base, tax, day=15):
    return vat_declaration.InvoiceLineRecord(
        direction=direction,
        tax_rate=rate,
        base_amount=Decimal(str(base)),
        tax_amount=Decimal(str(tax)),
        invoice_date=date(2024, 3, day),
    )


def _sample_declaration(period=PERIOD_MONTHLY):
    records = [
        _line("sale", 10, 1000, 100),
        _line("sale", 8, 500, 40),
        _line("purchase", 10, 200, 20),
    ]
    return vat_declaration.compute_declaration(
        records, period, prior_carryover=Decimal("30")
    )


def _sample_taxpayer():
    return vat_declaration_xml.TaxpayerProfile(
        mst="0101234567",
        name="Cong ty CP ABC Viet Nam",
        address="123 Le Loi",
        district="Quan 1",
        province="TP. Ho Chi Minh",
        phone="0287654321",
        email="ke-toan@example.com",
    )


# --- TaxpayerProfile guards --------------------------------------------------


def test_taxpayer_profile_requires_non_empty_mst():
    with pytest.raises(vat_declaration.DeclarationFormatError):
        vat_declaration_xml.TaxpayerProfile(mst="", name="Cong ty A")


def test_taxpayer_profile_requires_non_empty_name():
    with pytest.raises(vat_declaration.DeclarationFormatError):
        vat_declaration_xml.TaxpayerProfile(mst="0101234567", name="   ")


def test_taxpayer_profile_optional_fields_default_to_none():
    profile = vat_declaration_xml.TaxpayerProfile(
        mst="0101234567", name="Cong ty A"
    )
    assert profile.address is None
    assert profile.email is None


# --- Element graph -----------------------------------------------------------


def test_build_declaration_element_root_tag_is_h_so_thue_dtu():
    root = vat_declaration_xml.build_declaration_element(
        _sample_declaration(), _sample_taxpayer()
    )
    assert root.tag == vat_declaration_xml.ROOT_TAG
    assert root.tag == "HSoThueDTu"


def test_build_declaration_element_contains_one_h_so_khai_thue():
    root = vat_declaration_xml.build_declaration_element(
        _sample_declaration(), _sample_taxpayer()
    )
    bodies = root.findall(vat_declaration_xml.DECLARATION_TAG)
    assert len(bodies) == 1


def test_header_block_carries_taxpayer_identity():
    root = vat_declaration_xml.build_declaration_element(
        _sample_declaration(), _sample_taxpayer()
    )
    taxpayer_block = root.find(
        f"{vat_declaration_xml.DECLARATION_TAG}/"
        f"{vat_declaration_xml.HEADER_TAG}/"
        f"{vat_declaration_xml.TAXPAYER_TAG}"
    )
    assert taxpayer_block is not None
    assert taxpayer_block.findtext("mst") == "0101234567"
    assert taxpayer_block.findtext("tenNNT") == "Cong ty CP ABC Viet Nam"
    assert taxpayer_block.findtext("dchiNNT") == "123 Le Loi"
    assert taxpayer_block.findtext("dthoaiNNT") == "0287654321"
    assert taxpayer_block.findtext("emailNNT") == "ke-toan@example.com"


def test_optional_taxpayer_fields_are_omitted_when_blank():
    spare = vat_declaration_xml.TaxpayerProfile(
        mst="0101234567", name="Cong ty A"
    )
    root = vat_declaration_xml.build_declaration_element(
        _sample_declaration(), spare
    )
    taxpayer_block = root.find(
        f"{vat_declaration_xml.DECLARATION_TAG}/"
        f"{vat_declaration_xml.HEADER_TAG}/"
        f"{vat_declaration_xml.TAXPAYER_TAG}"
    )
    assert taxpayer_block.find("dchiNNT") is None
    assert taxpayer_block.find("emailNNT") is None


def test_declaration_meta_carries_form_code_and_period_for_monthly():
    decl = _sample_declaration(PERIOD_MONTHLY)
    root = vat_declaration_xml.build_declaration_element(decl, _sample_taxpayer())
    meta = root.find(
        f"{vat_declaration_xml.DECLARATION_TAG}/"
        f"{vat_declaration_xml.HEADER_TAG}/"
        f"{vat_declaration_xml.DECLARATION_META_TAG}"
    )
    assert meta is not None
    assert meta.findtext("maTKhai") == "01/GTGT"
    assert meta.findtext("tenTKhai") == "To khai thue GTGT"
    assert meta.findtext(
        f"{vat_declaration_xml.PERIOD_WRAPPER_TAG}/"
        f"{vat_declaration_xml.PERIOD_TAG}"
    ) == "03/2024"


def test_declaration_meta_period_token_for_quarterly():
    decl = _sample_declaration(PERIOD_QUARTERLY)
    root = vat_declaration_xml.build_declaration_element(decl, _sample_taxpayer())
    token = root.find(
        f"{vat_declaration_xml.DECLARATION_TAG}/"
        f"{vat_declaration_xml.HEADER_TAG}/"
        f"{vat_declaration_xml.DECLARATION_META_TAG}/"
        f"{vat_declaration_xml.PERIOD_WRAPPER_TAG}/"
        f"{vat_declaration_xml.PERIOD_TAG}"
    )
    assert token.text == "1/2024"


def test_declaration_type_round_trips_in_loai_tkhai():
    decl = _sample_declaration()
    taxpayer = _sample_taxpayer()
    original = vat_declaration_xml.build_declaration_element(
        decl, taxpayer, declaration_type="C"
    )
    amended = vat_declaration_xml.build_declaration_element(
        decl, taxpayer, declaration_type="B"
    )
    assert original.find(
        f"{vat_declaration_xml.DECLARATION_TAG}/"
        f"{vat_declaration_xml.HEADER_TAG}/"
        f"{vat_declaration_xml.DECLARATION_META_TAG}/loaiTKhai"
    ).text == "C"
    assert amended.find(
        f"{vat_declaration_xml.DECLARATION_TAG}/"
        f"{vat_declaration_xml.HEADER_TAG}/"
        f"{vat_declaration_xml.DECLARATION_META_TAG}/loaiTKhai"
    ).text == "B"


def test_invalid_declaration_type_is_rejected():
    with pytest.raises(vat_declaration.DeclarationFormatError):
        vat_declaration_xml.build_declaration_element(
            _sample_declaration(),
            _sample_taxpayer(),
            declaration_type="X",
        )


def test_indicator_block_contains_every_chi_tieu_in_order():
    decl = _sample_declaration()
    root = vat_declaration_xml.build_declaration_element(decl, _sample_taxpayer())
    indicators_block = root.find(
        f"{vat_declaration_xml.DECLARATION_TAG}/"
        f"{vat_declaration_xml.INDICATORS_TAG}"
    )
    assert indicators_block is not None
    actual_tags = [child.tag for child in indicators_block]
    expected_tags = [
        f"ct{code}" for code in vat_declaration.DECLARATION_INDICATOR_CODES
    ]
    assert actual_tags == expected_tags


def test_indicator_values_match_decimal_value_when_integer():
    decl = _sample_declaration()
    root = vat_declaration_xml.build_declaration_element(decl, _sample_taxpayer())
    indicators_block = root.find(
        f"{vat_declaration_xml.DECLARATION_TAG}/"
        f"{vat_declaration_xml.INDICATORS_TAG}"
    )
    for code in vat_declaration.DECLARATION_INDICATOR_CODES:
        rendered = indicators_block.find(f"ct{code}").text
        expected = decl.value(code)
        assert rendered == str(int(expected.quantize(Decimal("1")))), code


def test_indicator_block_renders_decimal_amounts_as_integer_vnd():
    """HTKK expects integer VND amounts (no thousand separators)."""
    period = vat_declaration.DeclarationPeriod.monthly(2024, 3)
    records = [_line("sale", 10, Decimal("1500.49"), Decimal("150.49"))]
    decl = vat_declaration.compute_declaration(records, period)
    root = vat_declaration_xml.build_declaration_element(decl, _sample_taxpayer())
    indicators_block = root.find(
        f"{vat_declaration_xml.DECLARATION_TAG}/"
        f"{vat_declaration_xml.INDICATORS_TAG}"
    )
    rendered_32 = indicators_block.find("ct32").text
    assert "," not in rendered_32
    assert "." not in rendered_32


# --- Serialization -----------------------------------------------------------


def test_build_declaration_xml_is_well_formed_utf8():
    payload = vat_declaration_xml.build_declaration_xml(
        _sample_declaration(), _sample_taxpayer()
    )
    assert isinstance(payload, bytes)
    parsed = ET.fromstring(payload)
    assert parsed.tag == "HSoThueDTu"


def test_build_declaration_xml_declares_xml_prolog():
    payload = vat_declaration_xml.build_declaration_xml(
        _sample_declaration(), _sample_taxpayer()
    )
    assert payload.startswith(b"<?xml")
    assert b"encoding='utf-8'" in payload or b'encoding="utf-8"' in payload


def test_suggested_filename_includes_mst_and_period():
    decl = _sample_declaration()
    name = vat_declaration_xml.suggested_filename(decl, _sample_taxpayer())
    assert name.startswith("ToKhai_01GTGT_0101234567_")
    assert name.endswith(".xml")
    assert "03_2024" in name


def test_suggested_filename_strips_branch_separator():
    decl = _sample_declaration()
    branched = vat_declaration_xml.TaxpayerProfile(
        mst="0101234567-001", name="Cong ty A - Chi nhanh Ha Noi"
    )
    name = vat_declaration_xml.suggested_filename(decl, branched)
    assert "0101234567001" in name
    assert "-" not in name.split("_")[2]


def test_models_init_registers_xml_module():
    init_text = (ADDON_ROOT / "models" / "__init__.py").read_text(encoding="utf-8")
    assert "from . import vat_declaration_xml" in init_text


def test_wrapper_module_imports_xml_helper():
    from l10n_vn_vat_accounting.models import l10n_vn_vat_declaration

    assert l10n_vn_vat_declaration.vat_declaration_xml is vat_declaration_xml


# --- ir.model.access.csv -----------------------------------------------------


def test_access_csv_exists():
    assert ACCESS_CSV.is_file()


def _read_access_rows():
    with ACCESS_CSV.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_access_csv_grants_invoice_group_read_write_create():
    rows = _read_access_rows()
    invoice = next(
        (r for r in rows
         if r["group_id:id"] == "account.group_account_invoice"
         and r["model_id:id"] == "model_l10n_vn_vat_declaration"),
        None,
    )
    assert invoice is not None
    assert invoice["perm_read"] == "1"
    assert invoice["perm_write"] == "1"
    assert invoice["perm_create"] == "1"
    assert invoice["perm_unlink"] == "0"


def test_access_csv_grants_manager_group_full_control():
    rows = _read_access_rows()
    manager = next(
        (r for r in rows
         if r["group_id:id"] == "account.group_account_manager"
         and r["model_id:id"] == "model_l10n_vn_vat_declaration"),
        None,
    )
    assert manager is not None
    assert manager["perm_read"] == "1"
    assert manager["perm_write"] == "1"
    assert manager["perm_create"] == "1"
    assert manager["perm_unlink"] == "1"


def test_access_csv_separates_invoice_from_manager_permissions():
    rows = _read_access_rows()
    invoice = next(
        r for r in rows
        if r["group_id:id"] == "account.group_account_invoice"
    )
    manager = next(
        r for r in rows
        if r["group_id:id"] == "account.group_account_manager"
    )
    # Junior accountants must NOT have unlink; manager must.
    assert invoice["perm_unlink"] == "0"
    assert manager["perm_unlink"] == "1"


# --- security.xml -----------------------------------------------------------


def test_security_xml_is_well_formed():
    tree = ET.parse(SECURITY_XML)
    assert tree.getroot().tag == "odoo"


def test_security_xml_declares_per_company_rule():
    tree = ET.parse(SECURITY_XML)
    rule = next(
        (r for r in tree.getroot().iter("record")
         if r.get("model") == "ir.rule"
         and r.get("id") == "rule_l10n_vn_vat_declaration_company"),
        None,
    )
    assert rule is not None
    domain = rule.find("./field[@name='domain_force']")
    assert domain is not None
    assert "company_id" in (domain.text or "")
    assert "company_ids" in (domain.text or "")


def test_security_xml_locks_after_export_rule_targets_invoice_group():
    tree = ET.parse(SECURITY_XML)
    rule = next(
        (r for r in tree.getroot().iter("record")
         if r.get("model") == "ir.rule"
         and r.get("id") == "rule_l10n_vn_vat_declaration_lock_after_export"),
        None,
    )
    assert rule is not None
    groups = rule.find("./field[@name='groups']")
    assert groups is not None
    assert "account.group_account_invoice" in (groups.get("eval") or "")
    domain = rule.find("./field[@name='domain_force']")
    assert domain is not None
    assert "xml_file" in (domain.text or "")


# --- demo data --------------------------------------------------------------


def test_demo_xml_exists():
    assert DEMO_XML.is_file()


def test_demo_xml_is_well_formed():
    tree = ET.parse(DEMO_XML)
    assert tree.getroot().tag == "odoo"


def test_demo_xml_ships_at_least_two_partners():
    tree = ET.parse(DEMO_XML)
    partner_records = [
        r for r in tree.getroot().iter("record")
        if r.get("model") == "res.partner"
    ]
    assert len(partner_records) >= 2


def test_demo_xml_ships_a_draft_declaration_record():
    tree = ET.parse(DEMO_XML)
    declaration = next(
        (r for r in tree.getroot().iter("record")
         if r.get("model") == "l10n.vn.vat.declaration"),
        None,
    )
    assert declaration is not None
    period_mode = declaration.find("./field[@name='period_mode']")
    assert period_mode is not None
    assert (period_mode.text or "").strip() in ("month", "quarter")


def test_demo_partners_are_vietnamese():
    tree = ET.parse(DEMO_XML)
    countries = [
        r.get("ref")
        for record in tree.getroot().iter("record")
        if record.get("model") == "res.partner"
        for r in record.findall("./field[@name='country_id']")
    ]
    assert countries, "demo partners must declare country_id"
    assert all(country == "base.vn" for country in countries)


# --- manifest ----------------------------------------------------------------


def _read_manifest() -> dict:
    return ast.literal_eval(
        (ADDON_ROOT / "__manifest__.py").read_text(encoding="utf-8")
    )


def test_manifest_registers_access_csv():
    data = _read_manifest().get("data", [])
    assert "security/ir.model.access.csv" in data


def test_manifest_registers_security_xml():
    data = _read_manifest().get("data", [])
    assert "security/l10n_vn_vat_security.xml" in data


def test_manifest_loads_security_before_views():
    """Access rules must be in the registry before any model-facing
    data, otherwise views with ``groups`` references blow up at boot."""
    data = _read_manifest().get("data", [])
    access_idx = data.index("security/ir.model.access.csv")
    rules_idx = data.index("security/l10n_vn_vat_security.xml")
    views_idx = data.index("views/l10n_vn_vat_declaration_views.xml")
    assert access_idx < views_idx
    assert rules_idx < views_idx


def test_manifest_registers_demo_data_file():
    demo = _read_manifest().get("demo", [])
    assert "demo/l10n_vn_vat_demo.xml" in demo
