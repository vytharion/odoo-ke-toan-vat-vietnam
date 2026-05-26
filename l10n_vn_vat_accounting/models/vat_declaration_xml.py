"""HTKK-compatible XML serializer for the Mau 01/GTGT VAT declaration.

The General Department of Taxation (Tong cuc Thue) accepts electronic
filings of ``To khai thue GTGT - Mau 01/GTGT`` through the HTKK desktop
client and the iHTKK / eTax web portal. Both consume the same XML
envelope: an outer ``HSoThueDTu`` (electronic tax dossier) wrapping a
single ``HSoKhaiThue`` (tax declaration) whose ``CTieuTKhaiChinh``
(main indicator section) carries one element per Mau 01/GTGT chi tieu:

    <HSoThueDTu>
      <HSoKhaiThue>
        <TTinChung>
          <TTinDinhDanhNNT>
            <mst>0100109106</mst>
            <tenNNT>CONG TY ABC</tenNNT>
          </TTinDinhDanhNNT>
          <TKhaiThue>
            <maTKhai>01/GTGT</maTKhai>
            <tenTKhai>To khai thue GTGT</tenTKhai>
            <kyKKhaiThue>
              <kyKKhai>03/2024</kyKKhai>
            </kyKKhaiThue>
            <loaiTKhai>C</loaiTKhai>
          </TKhaiThue>
        </TTinChung>
        <CTieuTKhaiChinh>
          <ct22>0</ct22>
          <ct23>...</ct23>
          ...
        </CTieuTKhaiChinh>
      </HSoKhaiThue>
    </HSoThueDTu>

This module mirrors that envelope as a pure-stdlib
``xml.etree.ElementTree`` builder so pytest can exercise the layout
without booting an Odoo registry. The Odoo wrapper in
:mod:`l10n_vn_vat_declaration` only has to assemble a
:class:`TaxpayerProfile` from the active company and forward it to
:func:`build_declaration_xml`.

Reference: HTKK 5.x ``HSoThueDTu`` schema, Mau 01/GTGT — Phu luc II,
Thong tu 80/2021/TT-BTC.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional
from xml.etree import ElementTree as ET

from . import vat_declaration


DECLARATION_FORM_CODE = "01/GTGT"
DECLARATION_FORM_NAME = "To khai thue GTGT"
DECLARATION_TYPE_ORIGINAL = "C"  # C = chinh thuc (original filing)
DECLARATION_TYPE_AMENDED = "B"   # B = bo sung (amendment)
DECLARATION_TYPES = (DECLARATION_TYPE_ORIGINAL, DECLARATION_TYPE_AMENDED)

ROOT_TAG = "HSoThueDTu"
DECLARATION_TAG = "HSoKhaiThue"
HEADER_TAG = "TTinChung"
TAXPAYER_TAG = "TTinDinhDanhNNT"
DECLARATION_META_TAG = "TKhaiThue"
PERIOD_WRAPPER_TAG = "kyKKhaiThue"
PERIOD_TAG = "kyKKhai"
INDICATORS_TAG = "CTieuTKhaiChinh"
INDICATOR_TAG_PREFIX = "ct"


@dataclass(frozen=True)
class TaxpayerProfile:
    """Identity block (``TTinDinhDanhNNT``) required by HTKK."""

    mst: str
    name: str
    address: Optional[str] = None
    district: Optional[str] = None
    province: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.mst or not self.mst.strip():
            raise vat_declaration.DeclarationFormatError(
                "TaxpayerProfile.mst must not be empty"
            )
        if not self.name or not self.name.strip():
            raise vat_declaration.DeclarationFormatError(
                "TaxpayerProfile.name must not be empty"
            )


def _period_code(period: vat_declaration.DeclarationPeriod) -> str:
    """Render a DeclarationPeriod as HTKK's ``MM/YYYY`` / ``Q/YYYY`` token."""
    label = period.label
    if label.startswith("Thang"):
        month = label.split()[1].split("/")[0]
        year = label.split("/")[1]
        return f"{month}/{year}"
    if label.startswith("Quy"):
        quarter = label.split()[1].split("/")[0]
        year = label.split("/")[1]
        return f"{quarter}/{year}"
    raise vat_declaration.DeclarationFormatError(
        f"unsupported period label for HTKK XML export: {label!r}"
    )


def _indicator_tag(code: str) -> str:
    """``"32a"`` → ``"ct32a"``."""
    return f"{INDICATOR_TAG_PREFIX}{code}"


def _format_amount(value: Decimal) -> str:
    """HTKK expects integer VND amounts with no thousand separators."""
    quantized = Decimal(value).quantize(Decimal("1"))
    return str(int(quantized))


def _append_text_child(parent: ET.Element, tag: str, text: Optional[str]) -> None:
    """Append ``<tag>text</tag>`` only when ``text`` is a non-empty string."""
    if text is None:
        return
    cleaned = str(text).strip()
    if not cleaned:
        return
    child = ET.SubElement(parent, tag)
    child.text = cleaned


def _build_taxpayer_block(parent: ET.Element, taxpayer: TaxpayerProfile) -> None:
    block = ET.SubElement(parent, TAXPAYER_TAG)
    _append_text_child(block, "mst", taxpayer.mst)
    _append_text_child(block, "tenNNT", taxpayer.name)
    _append_text_child(block, "dchiNNT", taxpayer.address)
    _append_text_child(block, "quanHuyenNNT", taxpayer.district)
    _append_text_child(block, "tinhTPhoNNT", taxpayer.province)
    _append_text_child(block, "dthoaiNNT", taxpayer.phone)
    _append_text_child(block, "emailNNT", taxpayer.email)


def _build_declaration_meta(
    parent: ET.Element,
    period: vat_declaration.DeclarationPeriod,
    declaration_type: str,
) -> None:
    meta = ET.SubElement(parent, DECLARATION_META_TAG)
    _append_text_child(meta, "maTKhai", DECLARATION_FORM_CODE)
    _append_text_child(meta, "tenTKhai", DECLARATION_FORM_NAME)
    period_block = ET.SubElement(meta, PERIOD_WRAPPER_TAG)
    _append_text_child(period_block, PERIOD_TAG, _period_code(period))
    _append_text_child(meta, "loaiTKhai", declaration_type)


def _build_header(
    parent: ET.Element,
    taxpayer: TaxpayerProfile,
    period: vat_declaration.DeclarationPeriod,
    declaration_type: str,
) -> None:
    header = ET.SubElement(parent, HEADER_TAG)
    _build_taxpayer_block(header, taxpayer)
    _build_declaration_meta(header, period, declaration_type)


def _build_indicator_block(
    parent: ET.Element,
    declaration: vat_declaration.VatDeclaration,
) -> None:
    block = ET.SubElement(parent, INDICATORS_TAG)
    for code in vat_declaration.DECLARATION_INDICATOR_CODES:
        child = ET.SubElement(block, _indicator_tag(code))
        child.text = _format_amount(declaration.value(code))


def build_declaration_element(
    declaration: vat_declaration.VatDeclaration,
    taxpayer: TaxpayerProfile,
    declaration_type: str = DECLARATION_TYPE_ORIGINAL,
) -> ET.Element:
    """Return the in-memory ``HSoThueDTu`` ``ElementTree.Element`` root.

    Exposed separately from :func:`build_declaration_xml` so tests can
    introspect the element graph (children, attributes, text) without
    re-parsing serialized bytes.
    """
    if declaration_type not in DECLARATION_TYPES:
        raise vat_declaration.DeclarationFormatError(
            f"declaration_type must be one of {DECLARATION_TYPES}, "
            f"got {declaration_type!r}"
        )

    root = ET.Element(ROOT_TAG)
    body = ET.SubElement(root, DECLARATION_TAG)
    _build_header(body, taxpayer, declaration.period, declaration_type)
    _build_indicator_block(body, declaration)
    return root


def build_declaration_xml(
    declaration: vat_declaration.VatDeclaration,
    taxpayer: TaxpayerProfile,
    declaration_type: str = DECLARATION_TYPE_ORIGINAL,
) -> bytes:
    """Serialize the declaration into a UTF-8 XML document with declaration."""
    root = build_declaration_element(declaration, taxpayer, declaration_type)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def suggested_filename(
    declaration: vat_declaration.VatDeclaration,
    taxpayer: TaxpayerProfile,
) -> str:
    """Return a stable, HTKK-friendly filename for the export."""
    period_token = _period_code(declaration.period).replace("/", "_")
    mst_token = taxpayer.mst.replace("-", "")
    return f"ToKhai_01GTGT_{mst_token}_{period_token}.xml"
