"""Pure-Python loader for the Thong tu 200 chart of accounts seed.

This module exists so we can validate the seed CSV without booting an
Odoo runtime. Odoo itself ingests the CSV through ``account.account.template``
via the ``data`` entry in ``__manifest__.py``; the helpers here mirror that
ingestion shape closely enough to unit-test inside pytest.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

ADDON_ROOT = Path(__file__).resolve().parent.parent
CHART_CSV_PATH = ADDON_ROOT / "data" / "account.account.template.csv"
CHART_TEMPLATE_XML_ID = "l10n_vn_vat_accounting.vn_chart_template_tt200"

VALID_ACCOUNT_TYPES = frozenset({
    "asset_receivable",
    "asset_cash",
    "asset_current",
    "asset_non_current",
    "asset_prepayments",
    "asset_fixed",
    "liability_payable",
    "liability_credit_card",
    "liability_current",
    "liability_non_current",
    "equity",
    "equity_unaffected",
    "income",
    "income_other",
    "expense",
    "expense_depreciation",
    "expense_direct_cost",
    "off_balance",
})

TT200_CLASS_LABELS = {
    "1": "Tai san ngan han",
    "2": "Tai san dai han",
    "3": "No phai tra",
    "4": "Von chu so huu",
    "5": "Doanh thu",
    "6": "Chi phi san xuat, kinh doanh",
    "7": "Thu nhap khac",
    "8": "Chi phi khac",
    "9": "Xac dinh ket qua kinh doanh",
    "0": "Tai khoan ngoai bang",
}


@dataclass(frozen=True)
class AccountTemplate:
    xml_id: str
    code: str
    name: str
    account_type: str
    reconcile: bool
    chart_template_id: str

    @property
    def tt200_class(self) -> str:
        return self.code[0]

    @property
    def class_label(self) -> str:
        return TT200_CLASS_LABELS[self.tt200_class]


def _parse_bool(raw: str) -> bool:
    value = raw.strip().lower()
    if value in {"true", "1", "yes"}:
        return True
    if value in {"false", "0", "no", ""}:
        return False
    raise ValueError(f"unrecognised boolean literal: {raw!r}")


def _row_to_template(row: dict) -> AccountTemplate:
    return AccountTemplate(
        xml_id=row["id"].strip(),
        code=row["code"].strip(),
        name=row["name"].strip(),
        account_type=row["account_type"].strip(),
        reconcile=_parse_bool(row["reconcile"]),
        chart_template_id=row["chart_template_id:id"].strip(),
    )


def iter_account_templates(csv_path: Path = CHART_CSV_PATH) -> Iterator[AccountTemplate]:
    with csv_path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            yield _row_to_template(row)


def load_account_templates(csv_path: Path = CHART_CSV_PATH) -> list[AccountTemplate]:
    return list(iter_account_templates(csv_path))


def find_by_code(templates: Iterable[AccountTemplate], code: str) -> AccountTemplate:
    for template in templates:
        if template.code == code:
            return template
    raise LookupError(f"no Thong tu 200 account with code {code!r}")
