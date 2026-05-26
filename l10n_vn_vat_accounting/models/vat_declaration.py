"""Pure-Python aggregation engine for the Mau 01/GTGT VAT declaration.

The Vietnamese ``To khai thue GTGT - Mau 01/GTGT`` (issued under
Thong tu 80/2021/TT-BTC, Phu luc II) requires monthly or quarterly
aggregation of every hoa don GTGT into ~17 numbered indicators
(``chi tieu``) referenced by code: ``[22]``, ``[23]``, ``[24]``, ...
``[43]``. Those indicators feed directly into the QWeb form that the
accountant prints / files at the tax office.

This module mirrors that contract as a dataclass pipeline with **no**
Odoo dependency so the ORM-free pytest suite can prove the formulas
end-to-end:

    [25] = [24] + [22]                       # deductible input VAT
    [27] = [29] + [30] + [32] + [32a]        # taxable sales base
    [28] = [31] + [33]                       # taxable sales output VAT
    [34] = [26] + [27]                       # grand-total sales
    [35] = [28]                              # output VAT alias
    [40] = max(0, [35] - [25])               # VAT payable this period
    [43] = max(0, [25] - [35])               # VAT carryover to next period

The Odoo wrapper in :mod:`l10n_vn_vat_declaration` reads invoice lines
out of ``account.move.line`` records, materialises them as
:class:`InvoiceLineRecord` instances, then defers to
:func:`compute_declaration` for the arithmetic. That keeps every
formula above unit-testable without booting an Odoo registry.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Iterable, Optional, Tuple


SALE = "sale"
PURCHASE = "purchase"
DIRECTIONS = (SALE, PURCHASE)

TAXABLE_RATES = (0, 5, 8, 10)


class DeclarationFormatError(ValueError):
    """Raised when input does not satisfy the Mau 01/GTGT contract."""


# Indicator metadata: tuple of (code, label). Order matches the order
# of the printed Mau 01/GTGT form so the QWeb template can iterate
# `lines` and emit rows top-to-bottom without re-sorting.
DECLARATION_INDICATORS: Tuple[Tuple[str, str], ...] = (
    ("22", "Thue GTGT con duoc khau tru ky truoc chuyen sang"),
    ("23", "Gia tri HHDV mua vao"),
    ("24", "Thue GTGT HHDV mua vao"),
    ("25", "Tong thue GTGT dau vao duoc khau tru"),
    ("26", "HHDV ban ra khong chiu thue GTGT"),
    ("27", "Tong doanh thu HHDV ban ra chiu thue"),
    ("28", "Tong thue GTGT cua HHDV ban ra"),
    ("29", "Doanh thu HHDV ban ra chiu thue 0%"),
    ("30", "Doanh thu HHDV ban ra chiu thue 5%"),
    ("31", "Thue GTGT HHDV ban ra chiu thue 5%"),
    ("32", "Doanh thu HHDV ban ra chiu thue 10%"),
    ("32a", "Doanh thu HHDV ban ra chiu thue 8%"),
    ("33", "Thue GTGT HHDV ban ra chiu thue 8% va 10%"),
    ("34", "Tong doanh thu HHDV ban ra"),
    ("35", "Tong thue GTGT cua HHDV ban ra"),
    ("40", "Thue GTGT phai nop"),
    ("43", "Thue GTGT con duoc khau tru chuyen sang ky sau"),
)
DECLARATION_INDICATOR_CODES = tuple(code for code, _ in DECLARATION_INDICATORS)


ZERO = Decimal("0")


def _as_decimal(value, name: str) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, str)):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    raise DeclarationFormatError(
        f"{name} must be Decimal/int/str/float, got {type(value).__name__}"
    )


@dataclass(frozen=True)
class DeclarationPeriod:
    """One filing period: a date range plus its human label."""

    date_from: date
    date_to: date
    label: str

    @classmethod
    def monthly(cls, year: int, month: int) -> "DeclarationPeriod":
        if not 1 <= month <= 12:
            raise DeclarationFormatError(
                f"month must be 1..12, got {month!r}"
            )
        last_day = calendar.monthrange(year, month)[1]
        return cls(
            date_from=date(year, month, 1),
            date_to=date(year, month, last_day),
            label=f"Thang {month:02d}/{year}",
        )

    @classmethod
    def quarterly(cls, year: int, quarter: int) -> "DeclarationPeriod":
        if not 1 <= quarter <= 4:
            raise DeclarationFormatError(
                f"quarter must be 1..4, got {quarter!r}"
            )
        start_month = (quarter - 1) * 3 + 1
        end_month = start_month + 2
        last_day = calendar.monthrange(year, end_month)[1]
        return cls(
            date_from=date(year, start_month, 1),
            date_to=date(year, end_month, last_day),
            label=f"Quy {quarter}/{year}",
        )

    def contains(self, when: date) -> bool:
        return self.date_from <= when <= self.date_to


@dataclass(frozen=True)
class InvoiceLineRecord:
    """One normalized invoice line ready for aggregation.

    Mirrors what the Odoo wrapper extracts from an ``account.move.line``:
    direction (sale / purchase), the VAT rate as an integer
    (``None`` marks the exempt case used by indicator ``[26]``), the
    pre-tax base amount, the VAT amount, and the invoice date the line
    belongs to.
    """

    direction: str
    tax_rate: Optional[int]
    base_amount: Decimal
    tax_amount: Decimal
    invoice_date: date

    def __post_init__(self) -> None:
        if self.direction not in DIRECTIONS:
            raise DeclarationFormatError(
                f"direction must be one of {DIRECTIONS}, got {self.direction!r}"
            )
        if self.tax_rate is not None and self.tax_rate not in TAXABLE_RATES:
            raise DeclarationFormatError(
                f"tax_rate must be None or one of {TAXABLE_RATES}, "
                f"got {self.tax_rate!r}"
            )
        if not isinstance(self.invoice_date, date):
            raise DeclarationFormatError(
                f"invoice_date must be datetime.date, "
                f"got {type(self.invoice_date).__name__}"
            )

    @property
    def is_taxable_sale(self) -> bool:
        return self.direction == SALE and self.tax_rate is not None

    @property
    def is_exempt_sale(self) -> bool:
        return self.direction == SALE and self.tax_rate is None

    @property
    def is_purchase(self) -> bool:
        return self.direction == PURCHASE


@dataclass(frozen=True)
class DeclarationLine:
    """One row of the printed Mau 01/GTGT: code, label, value."""

    code: str
    label: str
    value: Decimal


@dataclass(frozen=True)
class VatDeclaration:
    """The full computed Mau 01/GTGT for one filing period."""

    period: DeclarationPeriod
    lines: Tuple[DeclarationLine, ...]
    prior_carryover: Decimal = ZERO

    def get_line(self, code: str) -> DeclarationLine:
        for line in self.lines:
            if line.code == code:
                return line
        raise KeyError(f"no Mau 01/GTGT indicator {code!r}")

    def value(self, code: str) -> Decimal:
        return self.get_line(code).value

    def to_dict(self) -> dict:
        return {line.code: line.value for line in self.lines}


def _filter_period(
    records: Iterable[InvoiceLineRecord],
    period: DeclarationPeriod,
) -> list:
    return [r for r in records if period.contains(r.invoice_date)]


def _sum(values: Iterable[Decimal]) -> Decimal:
    total = ZERO
    for value in values:
        total += value
    return total


def _sale_base_at(records, rate: int) -> Decimal:
    return _sum(
        r.base_amount for r in records
        if r.is_taxable_sale and r.tax_rate == rate
    )


def _sale_tax_at(records, rate: int) -> Decimal:
    return _sum(
        r.tax_amount for r in records
        if r.is_taxable_sale and r.tax_rate == rate
    )


def _build_lines(values: dict) -> Tuple[DeclarationLine, ...]:
    return tuple(
        DeclarationLine(code=code, label=label, value=values[code])
        for code, label in DECLARATION_INDICATORS
    )


def compute_declaration(
    records: Iterable[InvoiceLineRecord],
    period: DeclarationPeriod,
    prior_carryover: Decimal = ZERO,
) -> VatDeclaration:
    """Aggregate ``records`` into a :class:`VatDeclaration` for ``period``.

    ``prior_carryover`` is indicator ``[22]`` — the residual deductible
    VAT carried over from the previous period. It must be >= 0; a
    negative value would mean the previous period under-declared
    payable VAT, which Mau 01/GTGT does not encode.
    """
    prior = _as_decimal(prior_carryover, "prior_carryover")
    if prior < ZERO:
        raise DeclarationFormatError(
            f"prior_carryover must be >= 0, got {prior}"
        )

    in_period = _filter_period(records, period)

    purchase_base = _sum(r.base_amount for r in in_period if r.is_purchase)
    purchase_tax = _sum(r.tax_amount for r in in_period if r.is_purchase)

    sale_exempt_base = _sum(
        r.base_amount for r in in_period if r.is_exempt_sale
    )

    sale_base_0 = _sale_base_at(in_period, 0)
    sale_base_5 = _sale_base_at(in_period, 5)
    sale_base_8 = _sale_base_at(in_period, 8)
    sale_base_10 = _sale_base_at(in_period, 10)
    sale_tax_5 = _sale_tax_at(in_period, 5)
    sale_tax_8 = _sale_tax_at(in_period, 8)
    sale_tax_10 = _sale_tax_at(in_period, 10)
    sale_tax_8_10 = sale_tax_8 + sale_tax_10
    sale_taxable_base = sale_base_0 + sale_base_5 + sale_base_8 + sale_base_10
    sale_taxable_tax = sale_tax_5 + sale_tax_8_10
    sale_grand_total = sale_exempt_base + sale_taxable_base

    deductible = purchase_tax + prior

    delta = sale_taxable_tax - deductible
    if delta >= ZERO:
        vat_payable = delta
        vat_carryover = ZERO
    else:
        vat_payable = ZERO
        vat_carryover = -delta

    values = {
        "22": prior,
        "23": purchase_base,
        "24": purchase_tax,
        "25": deductible,
        "26": sale_exempt_base,
        "27": sale_taxable_base,
        "28": sale_taxable_tax,
        "29": sale_base_0,
        "30": sale_base_5,
        "31": sale_tax_5,
        "32": sale_base_10,
        "32a": sale_base_8,
        "33": sale_tax_8_10,
        "34": sale_grand_total,
        "35": sale_taxable_tax,
        "40": vat_payable,
        "43": vat_carryover,
    }

    return VatDeclaration(
        period=period,
        lines=_build_lines(values),
        prior_carryover=prior,
    )
