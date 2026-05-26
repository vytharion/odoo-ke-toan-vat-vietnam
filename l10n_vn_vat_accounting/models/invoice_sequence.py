"""Pure-Python validators and counter for hoa don GTGT invoice numbering.

Two regulatory regimes are still in active circulation:

* Thong tu 39/2014/TT-BTC (paper / pre-2022 e-invoices).
  ``mau_so`` (template code) e.g. ``01GTKT0/001`` or ``01GTKT3/001``.
  ``ky_hieu`` (invoice symbol) e.g. ``AA/24E``.
* Thong tu 78/2021/TT-BTC + Decision 1450/QD-TCT (current e-invoices).
  ``mau_so`` is a single digit 1-6 (1 = VAT invoice).
  ``ky_hieu`` is 6 characters: ``[CK]YY[A-Z]{3}`` where C/K marks
  authenticated vs unauthenticated codes and ``YY`` is the year.

The Odoo model extension in :mod:`account_move` calls these helpers when
validating user input and when allocating the next monotonic number from
the per-(company, mau_so, ky_hieu) sequence.

The counter class is intentionally in-memory only; it exists so pytest
can exercise the gap-free monotonic contract without booting an Odoo
registry / ``ir.sequence`` table. Inside Odoo, the equivalent state is
held by ``ir.sequence`` records keyed by :func:`make_sequence_code`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

# Thong tu 39/2014 patterns ----------------------------------------------------

MAU_SO_TT39_RE = re.compile(r"^\d{2}[A-Z]{2,5}\d/\d{3}$")
KY_HIEU_TT39_RE = re.compile(r"^[A-Z]{2}/\d{2}[A-Z]$")

# Thong tu 78/2021 patterns ----------------------------------------------------

MAU_SO_TT78_RE = re.compile(r"^[1-6]$")
KY_HIEU_TT78_RE = re.compile(r"^[CK]\d{2}[A-Z]{3}$")

DEFAULT_NUMBER_PADDING = 8
DEFAULT_SEQUENCE_PREFIX = "vn.gtgt"


class InvoiceFormatError(ValueError):
    """Raised when mau_so or ky_hieu fail format validation."""


@dataclass(frozen=True)
class InvoiceIdentity:
    mau_so: str
    ky_hieu: str
    regime: str

    @property
    def is_tt39(self) -> bool:
        return self.regime == "tt39"

    @property
    def is_tt78(self) -> bool:
        return self.regime == "tt78"


def detect_mau_so_regime(value: str) -> Optional[str]:
    if MAU_SO_TT78_RE.match(value):
        return "tt78"
    if MAU_SO_TT39_RE.match(value):
        return "tt39"
    return None


def detect_ky_hieu_regime(value: str) -> Optional[str]:
    if KY_HIEU_TT78_RE.match(value):
        return "tt78"
    if KY_HIEU_TT39_RE.match(value):
        return "tt39"
    return None


def validate_mau_so(value: str) -> str:
    regime = detect_mau_so_regime(value or "")
    if regime is None:
        raise InvoiceFormatError(
            f"mau so {value!r} does not match TT39 ({MAU_SO_TT39_RE.pattern}) "
            f"nor TT78 ({MAU_SO_TT78_RE.pattern})"
        )
    return regime


def validate_ky_hieu(value: str) -> str:
    regime = detect_ky_hieu_regime(value or "")
    if regime is None:
        raise InvoiceFormatError(
            f"ky hieu {value!r} does not match TT39 ({KY_HIEU_TT39_RE.pattern}) "
            f"nor TT78 ({KY_HIEU_TT78_RE.pattern})"
        )
    return regime


def validate_invoice_identity(mau_so: str, ky_hieu: str) -> InvoiceIdentity:
    mau_regime = validate_mau_so(mau_so)
    ky_regime = validate_ky_hieu(ky_hieu)
    if mau_regime != ky_regime:
        raise InvoiceFormatError(
            f"mau so {mau_so!r} is {mau_regime} but ky hieu {ky_hieu!r} is "
            f"{ky_regime}; both fields must come from the same regulation"
        )
    return InvoiceIdentity(mau_so=mau_so, ky_hieu=ky_hieu, regime=mau_regime)


def format_invoice_number(seq_no: int, padding: int = DEFAULT_NUMBER_PADDING) -> str:
    if seq_no < 1:
        raise ValueError(f"invoice numbers start at 1, got {seq_no}")
    if padding < 1:
        raise ValueError(f"padding must be >=1, got {padding}")
    return str(seq_no).zfill(padding)


def make_sequence_code(
    company_id: int,
    mau_so: str,
    ky_hieu: str,
    prefix: str = DEFAULT_SEQUENCE_PREFIX,
) -> str:
    identity = validate_invoice_identity(mau_so, ky_hieu)
    return f"{prefix}.{company_id}.{identity.mau_so}.{identity.ky_hieu}"


@dataclass
class InvoiceNumberSequence:
    """Monotonic, gap-free in-memory counter for one (mau_so, ky_hieu).

    Vietnamese tax law requires invoice numbers within a single ky_hieu to
    be strictly increasing with no holes; a hole signals a missing /
    destroyed invoice and triggers a regulatory penalty. This class mirrors
    that contract so the unit tests can prove the Odoo override delivers
    the same guarantee.
    """

    company_id: int
    mau_so: str
    ky_hieu: str
    padding: int = DEFAULT_NUMBER_PADDING
    _next_value: int = field(default=1, init=False, repr=False)
    _last_issued: Optional[int] = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        validate_invoice_identity(self.mau_so, self.ky_hieu)
        if self.padding < 1:
            raise ValueError(f"padding must be >=1, got {self.padding}")

    @property
    def code(self) -> str:
        return make_sequence_code(self.company_id, self.mau_so, self.ky_hieu)

    @property
    def last_issued(self) -> Optional[int]:
        return self._last_issued

    def peek(self) -> str:
        return format_invoice_number(self._next_value, self.padding)

    def next(self) -> str:
        value = self._next_value
        formatted = format_invoice_number(value, self.padding)
        self._last_issued = value
        self._next_value = value + 1
        return formatted

    def reset(self, start: int = 1) -> None:
        if start < 1:
            raise ValueError(f"start must be >=1, got {start}")
        self._next_value = start
        self._last_issued = None
