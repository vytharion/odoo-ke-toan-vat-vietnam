"""Odoo wizard wrapping :mod:`vat_declaration` for the Mau 01/GTGT report.

The accountant picks a filing mode (month or quarter), a year, and a
period number; this wizard scans every posted ``account.move`` of the
appropriate type within that range, normalises each tax-bearing
``account.move.line`` into an :class:`InvoiceLineRecord`, and hands
the list to :func:`compute_declaration`. The resulting
:class:`VatDeclaration` populates 17 stored fields that the QWeb
template in ``reports/l10n_vn_vat_declaration_template.xml`` renders.

The same import-safe pattern from :mod:`account_move` and
:mod:`res_partner` lets pytest import this module without an Odoo
runtime: when ``from odoo import ...`` raises ``ImportError``, the
class definition is skipped entirely and only the pure-Python helpers
remain available.
"""

from __future__ import annotations

import base64

from . import vat_declaration
from . import vat_declaration_xml

try:  # pragma: no cover - exercised only inside an Odoo runtime
    from odoo import api, fields, models
    from odoo.exceptions import UserError
except ImportError:  # pragma: no cover - pytest path without Odoo installed
    api = fields = models = None
    UserError = Exception


PERIOD_MODE_MONTH = "month"
PERIOD_MODE_QUARTER = "quarter"
PERIOD_MODES = (PERIOD_MODE_MONTH, PERIOD_MODE_QUARTER)

SALE_MOVE_TYPES = ("out_invoice", "out_refund")
PURCHASE_MOVE_TYPES = ("in_invoice", "in_refund")


def build_period(mode: str, year: int, number: int) -> vat_declaration.DeclarationPeriod:
    """Translate a (mode, year, number) triple into a DeclarationPeriod."""
    if mode == PERIOD_MODE_MONTH:
        return vat_declaration.DeclarationPeriod.monthly(year, number)
    if mode == PERIOD_MODE_QUARTER:
        return vat_declaration.DeclarationPeriod.quarterly(year, number)
    raise vat_declaration.DeclarationFormatError(
        f"period mode must be one of {PERIOD_MODES}, got {mode!r}"
    )


if models is not None:  # pragma: no cover - executed by Odoo registry boot

    INDICATOR_FIELD_PREFIX = "indicator_"

    def _field_name(code: str) -> str:
        return f"{INDICATOR_FIELD_PREFIX}{code.replace('a', '_a')}"

    _INDICATOR_FIELDS = {
        code: _field_name(code)
        for code in vat_declaration.DECLARATION_INDICATOR_CODES
    }

    class VnVatDeclarationWizard(models.TransientModel):
        _name = "l10n.vn.vat.declaration"
        _description = "Tờ khai thuế GTGT - Mẫu 01/GTGT"

        period_mode = fields.Selection(
            selection=[
                (PERIOD_MODE_MONTH, "Thang (Monthly)"),
                (PERIOD_MODE_QUARTER, "Quy (Quarterly)"),
            ],
            default=PERIOD_MODE_MONTH,
            required=True,
        )
        period_year = fields.Integer(required=True)
        period_number = fields.Integer(
            string="Period number",
            required=True,
            help="Month 1-12 when period_mode=month, quarter 1-4 when "
                 "period_mode=quarter.",
        )
        period_label = fields.Char(readonly=True)
        prior_carryover = fields.Monetary(
            string="Thue GTGT khau tru ky truoc",
            default=0.0,
        )
        company_id = fields.Many2one(
            "res.company",
            default=lambda self: self.env.company,
            required=True,
        )
        currency_id = fields.Many2one(
            related="company_id.currency_id",
            readonly=True,
        )

        indicator_22 = fields.Monetary(string="[22]", readonly=True)
        indicator_23 = fields.Monetary(string="[23]", readonly=True)
        indicator_24 = fields.Monetary(string="[24]", readonly=True)
        indicator_25 = fields.Monetary(string="[25]", readonly=True)
        indicator_26 = fields.Monetary(string="[26]", readonly=True)
        indicator_27 = fields.Monetary(string="[27]", readonly=True)
        indicator_28 = fields.Monetary(string="[28]", readonly=True)
        indicator_29 = fields.Monetary(string="[29]", readonly=True)
        indicator_30 = fields.Monetary(string="[30]", readonly=True)
        indicator_31 = fields.Monetary(string="[31]", readonly=True)
        indicator_32 = fields.Monetary(string="[32]", readonly=True)
        indicator_32_a = fields.Monetary(string="[32a]", readonly=True)
        indicator_33 = fields.Monetary(string="[33]", readonly=True)
        indicator_34 = fields.Monetary(string="[34]", readonly=True)
        indicator_35 = fields.Monetary(string="[35]", readonly=True)
        indicator_40 = fields.Monetary(string="[40]", readonly=True)
        indicator_43 = fields.Monetary(string="[43]", readonly=True)

        declaration_type = fields.Selection(
            selection=[
                (vat_declaration_xml.DECLARATION_TYPE_ORIGINAL,
                 "Chinh thuc (Original)"),
                (vat_declaration_xml.DECLARATION_TYPE_AMENDED,
                 "Bo sung (Amendment)"),
            ],
            default=vat_declaration_xml.DECLARATION_TYPE_ORIGINAL,
            required=True,
        )
        xml_filename = fields.Char(readonly=True)
        xml_file = fields.Binary(
            string="HTKK XML",
            readonly=True,
            help="Mau 01/GTGT XML envelope ready to upload to HTKK / iHTKK.",
        )

        def _build_period(self) -> vat_declaration.DeclarationPeriod:
            self.ensure_one()
            try:
                return build_period(self.period_mode, self.period_year, self.period_number)
            except vat_declaration.DeclarationFormatError as exc:
                raise UserError(str(exc)) from exc

        def _move_domain(self, period) -> list:
            self.ensure_one()
            return [
                ("company_id", "=", self.company_id.id),
                ("state", "=", "posted"),
                ("move_type", "in", SALE_MOVE_TYPES + PURCHASE_MOVE_TYPES),
                ("invoice_date", ">=", period.date_from),
                ("invoice_date", "<=", period.date_to),
            ]

        def _line_direction(self, move):
            if move.move_type in SALE_MOVE_TYPES:
                return vat_declaration.SALE
            return vat_declaration.PURCHASE

        def _line_records(self, period) -> list:
            self.ensure_one()
            moves = self.env["account.move"].search(self._move_domain(period))
            records = []
            for move in moves:
                direction = self._line_direction(move)
                for line in move.invoice_line_ids:
                    record = self._line_to_record(line, direction, move.invoice_date)
                    if record is not None:
                        records.append(record)
            return records

        def _line_to_record(self, line, direction: str, invoice_date):
            rate = self._line_rate(line)
            base = vat_declaration._as_decimal(line.price_subtotal, "price_subtotal")
            tax = vat_declaration._as_decimal(
                line.price_total - line.price_subtotal, "tax_amount"
            )
            return vat_declaration.InvoiceLineRecord(
                direction=direction,
                tax_rate=rate,
                base_amount=base,
                tax_amount=tax,
                invoice_date=invoice_date,
            )

        def _line_rate(self, line):
            taxes = line.tax_ids
            if not taxes:
                return None
            rate = int(round(taxes[0].amount))
            if rate not in vat_declaration.TAXABLE_RATES:
                return None
            return rate

        def action_compute(self):
            self.ensure_one()
            period = self._build_period()
            records = self._line_records(period)
            declaration = vat_declaration.compute_declaration(
                records, period, prior_carryover=self.prior_carryover or 0
            )
            values = declaration.to_dict()
            updates = {"period_label": period.label}
            for code, field_name in _INDICATOR_FIELDS.items():
                updates[field_name] = float(values[code])
            self.write(updates)
            return {
                "type": "ir.actions.act_window",
                "res_model": self._name,
                "res_id": self.id,
                "view_mode": "form",
                "target": "new",
            }

        def action_print_report(self):
            self.ensure_one()
            return self.env.ref(
                "l10n_vn_vat_accounting.action_report_l10n_vn_vat_declaration"
            ).report_action(self)

        def _stored_values_as_decimal(self) -> dict:
            self.ensure_one()
            return {
                code: vat_declaration._as_decimal(
                    getattr(self, field_name) or 0, field_name
                )
                for code, field_name in _INDICATOR_FIELDS.items()
            }

        def _snapshot_declaration(self) -> vat_declaration.VatDeclaration:
            self.ensure_one()
            period = self._build_period()
            values = self._stored_values_as_decimal()
            lines = tuple(
                vat_declaration.DeclarationLine(code=code, label=label, value=values[code])
                for code, label in vat_declaration.DECLARATION_INDICATORS
            )
            return vat_declaration.VatDeclaration(
                period=period,
                lines=lines,
                prior_carryover=values["22"],
            )

        def _taxpayer_profile(self) -> vat_declaration_xml.TaxpayerProfile:
            self.ensure_one()
            partner = self.company_id.partner_id
            mst = (partner.vat or getattr(partner, "l10n_vn_mst", "")) or ""
            try:
                return vat_declaration_xml.TaxpayerProfile(
                    mst=mst,
                    name=self.company_id.name,
                    address=partner.street or None,
                    district=getattr(partner, "l10n_vn_district", None) or None,
                    province=partner.state_id.name if partner.state_id else None,
                    phone=partner.phone or None,
                    email=partner.email or None,
                )
            except vat_declaration.DeclarationFormatError as exc:
                raise UserError(str(exc)) from exc

        def action_export_xml(self):
            self.ensure_one()
            if not self.period_label:
                raise UserError(
                    "Tong hop so lieu before exporting the HTKK XML envelope."
                )
            declaration = self._snapshot_declaration()
            taxpayer = self._taxpayer_profile()
            payload = vat_declaration_xml.build_declaration_xml(
                declaration,
                taxpayer,
                declaration_type=self.declaration_type,
            )
            filename = vat_declaration_xml.suggested_filename(declaration, taxpayer)
            self.write({
                "xml_filename": filename,
                "xml_file": base64.b64encode(payload),
            })
            return {
                "type": "ir.actions.act_url",
                "url": (
                    "/web/content/?model=%s&id=%d&field=xml_file"
                    "&filename_field=xml_filename&download=true"
                ) % (self._name, self.id),
                "target": "self",
            }
