"""Pure-Python loaders for VAT tax groups, taxes, and fiscal positions.

These helpers mirror the Odoo data files in ``data/`` so pytest can verify
rate, account binding, group membership, and fiscal-position remapping
without booting an Odoo runtime. The Odoo install path is unchanged: the
addon ships these as ordinary ``account.tax.group`` / ``account.tax.template``
/ ``account.fiscal.position.template`` XML records via ``__manifest__.py``.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional, Tuple

ADDON_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ADDON_ROOT / "data"
TAX_GROUPS_XML_PATH = DATA_DIR / "account_tax_group_data.xml"
TAXES_XML_PATH = DATA_DIR / "account_tax_template_data.xml"
FISCAL_POSITIONS_XML_PATH = DATA_DIR / "account_fiscal_position_template_data.xml"

VAT_RATES = (0, 5, 8, 10)
VALID_TYPE_TAX_USE = frozenset({"sale", "purchase", "none"})
VALID_AMOUNT_TYPE = frozenset({"percent", "division", "fixed", "group"})

VAT_INPUT_ACCOUNT_XML_ID = "vn_tt200_1331"
VAT_OUTPUT_ACCOUNT_XML_ID = "vn_tt200_33311"
CHART_TEMPLATE_XML_ID = "vn_chart_template_tt200"
VN_COUNTRY_XML_ID = "base.vn"


@dataclass(frozen=True)
class VatTaxGroup:
    xml_id: str
    name: str
    sequence: int


@dataclass(frozen=True)
class RepartitionLine:
    repartition_type: str
    account_xml_id: Optional[str]


@dataclass(frozen=True)
class VatTax:
    xml_id: str
    name: str
    description: str
    amount: float
    amount_type: str
    type_tax_use: str
    tax_group_xml_id: str
    chart_template_xml_id: str
    invoice_repartition_lines: Tuple[RepartitionLine, ...]
    refund_repartition_lines: Tuple[RepartitionLine, ...]

    @property
    def vat_account_xml_id(self) -> Optional[str]:
        for line in self.invoice_repartition_lines:
            if line.repartition_type == "tax":
                return line.account_xml_id
        return None


@dataclass(frozen=True)
class FiscalPositionTaxMapping:
    src_tax_xml_id: str
    dest_tax_xml_id: Optional[str]


@dataclass(frozen=True)
class VatFiscalPosition:
    xml_id: str
    name: str
    sequence: int
    country_xml_id: Optional[str]
    auto_apply: bool
    tax_mappings: Tuple[FiscalPositionTaxMapping, ...]

    def mapping_for(self, src_xml_id: str) -> Optional[FiscalPositionTaxMapping]:
        for mapping in self.tax_mappings:
            if mapping.src_tax_xml_id == src_xml_id:
                return mapping
        return None


def _field(record: ET.Element, name: str) -> Optional[ET.Element]:
    return record.find(f"./field[@name='{name}']")


def _text(record: ET.Element, name: str, default: str = "") -> str:
    elem = _field(record, name)
    if elem is None or elem.text is None:
        return default
    return elem.text.strip()


def _ref(record: ET.Element, name: str) -> Optional[str]:
    elem = _field(record, name)
    if elem is None:
        return None
    return elem.get("ref")


def _eval_bool(record: ET.Element, name: str) -> bool:
    elem = _field(record, name)
    if elem is None:
        return False
    raw = (elem.get("eval") or elem.text or "False").strip().lower()
    return raw in {"true", "1"}


def _iter_records(xml_path: Path, model: str) -> Iterator[ET.Element]:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    for record in root.iter("record"):
        if record.get("model") == model:
            yield record


_TUPLE_RE = re.compile(r"\(\s*0\s*,\s*0\s*,\s*\{([^}]*)\}\s*\)")
_REP_TYPE_RE = re.compile(r"['\"]repartition_type['\"]\s*:\s*['\"]([^'\"]+)['\"]")
_ACCOUNT_RE = re.compile(r"['\"]account_id['\"]\s*:\s*ref\(\s*['\"]([^'\"]+)['\"]\s*\)")
_FACTOR_RE = re.compile(r"['\"]factor_percent['\"]\s*:\s*(-?\d+(?:\.\d+)?)")


def _parse_repartition_eval(raw: str) -> Tuple[RepartitionLine, ...]:
    lines: list[RepartitionLine] = []
    for match in _TUPLE_RE.finditer(raw):
        body = match.group(1)
        rep_match = _REP_TYPE_RE.search(body)
        if rep_match is None:
            continue
        account_match = _ACCOUNT_RE.search(body)
        account = account_match.group(1) if account_match else None
        lines.append(RepartitionLine(
            repartition_type=rep_match.group(1),
            account_xml_id=account,
        ))
    return tuple(lines)


def _parse_repartition_field(record: ET.Element, field_name: str) -> Tuple[RepartitionLine, ...]:
    elem = _field(record, field_name)
    if elem is None:
        return ()
    raw = elem.get("eval") or ""
    return _parse_repartition_eval(raw)


def load_tax_groups(xml_path: Path = TAX_GROUPS_XML_PATH) -> list[VatTaxGroup]:
    groups: list[VatTaxGroup] = []
    for record in _iter_records(xml_path, "account.tax.group"):
        groups.append(VatTaxGroup(
            xml_id=record.get("id", ""),
            name=_text(record, "name"),
            sequence=int(_text(record, "sequence", "10")),
        ))
    return groups


def _build_tax(record: ET.Element) -> VatTax:
    return VatTax(
        xml_id=record.get("id", ""),
        name=_text(record, "name"),
        description=_text(record, "description"),
        amount=float(_text(record, "amount", "0")),
        amount_type=_text(record, "amount_type", "percent"),
        type_tax_use=_text(record, "type_tax_use"),
        tax_group_xml_id=_ref(record, "tax_group_id") or "",
        chart_template_xml_id=_ref(record, "chart_template_id") or "",
        invoice_repartition_lines=_parse_repartition_field(
            record, "invoice_repartition_line_ids"
        ),
        refund_repartition_lines=_parse_repartition_field(
            record, "refund_repartition_line_ids"
        ),
    )


def load_taxes(xml_path: Path = TAXES_XML_PATH) -> list[VatTax]:
    return [_build_tax(record) for record in _iter_records(xml_path, "account.tax.template")]


def _collect_tax_mappings(xml_path: Path) -> dict[str, list[FiscalPositionTaxMapping]]:
    bucket: dict[str, list[FiscalPositionTaxMapping]] = {}
    for record in _iter_records(xml_path, "account.fiscal.position.tax.template"):
        position = _ref(record, "position_id") or ""
        src = _ref(record, "tax_src_id") or ""
        dest = _ref(record, "tax_dest_id")
        bucket.setdefault(position, []).append(
            FiscalPositionTaxMapping(src_tax_xml_id=src, dest_tax_xml_id=dest)
        )
    return bucket


def _build_fiscal_position(
    record: ET.Element,
    mappings: dict[str, list[FiscalPositionTaxMapping]],
) -> VatFiscalPosition:
    xml_id = record.get("id", "")
    return VatFiscalPosition(
        xml_id=xml_id,
        name=_text(record, "name"),
        sequence=int(_text(record, "sequence", "10")),
        country_xml_id=_ref(record, "country_id"),
        auto_apply=_eval_bool(record, "auto_apply"),
        tax_mappings=tuple(mappings.get(xml_id, [])),
    )


def load_fiscal_positions(
    xml_path: Path = FISCAL_POSITIONS_XML_PATH,
) -> list[VatFiscalPosition]:
    mappings = _collect_tax_mappings(xml_path)
    return [
        _build_fiscal_position(record, mappings)
        for record in _iter_records(xml_path, "account.fiscal.position.template")
    ]


def find_tax_by_xml_id(taxes: Iterable[VatTax], xml_id: str) -> VatTax:
    for tax in taxes:
        if tax.xml_id == xml_id:
            return tax
    raise LookupError(f"no VAT tax with xml_id {xml_id!r}")


def find_tax_group_by_xml_id(groups: Iterable[VatTaxGroup], xml_id: str) -> VatTaxGroup:
    for group in groups:
        if group.xml_id == xml_id:
            return group
    raise LookupError(f"no VAT tax group with xml_id {xml_id!r}")


def find_fiscal_position_by_xml_id(
    positions: Iterable[VatFiscalPosition], xml_id: str
) -> VatFiscalPosition:
    for position in positions:
        if position.xml_id == xml_id:
            return position
    raise LookupError(f"no fiscal position with xml_id {xml_id!r}")
