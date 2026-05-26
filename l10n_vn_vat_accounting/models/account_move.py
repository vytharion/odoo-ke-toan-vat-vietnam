"""Odoo extension that turns ``account.move`` into a hoa don GTGT.

Adds three Vietnamese-specific fields to every invoice:

* ``l10n_vn_invoice_template_code`` (mau so)
* ``l10n_vn_invoice_symbol`` (ky hieu)
* ``l10n_vn_invoice_number`` (the GTGT number, allocated on posting)

Format validation and per-symbol monotonic numbering are delegated to
:mod:`invoice_sequence` so the same contract can be exercised under
pytest without an Odoo runtime.
"""

from __future__ import annotations

from . import invoice_sequence

try:  # pragma: no cover - exercised only inside an Odoo runtime
    from odoo import api, fields, models
    from odoo.exceptions import UserError, ValidationError
except ImportError:  # pragma: no cover - pytest path without Odoo installed
    api = fields = models = None
    UserError = ValidationError = Exception


VAT_INVOICE_TYPES = ("out_invoice", "out_refund")


if models is not None:  # pragma: no cover - executed by Odoo registry boot

    class VnGtgtAccountMove(models.Model):
        _inherit = "account.move"

        l10n_vn_invoice_template_code = fields.Char(
            string="Mau so",
            help="Vietnamese VAT invoice template code (TT39 e.g. 01GTKT0/001, "
                 "TT78 e.g. 1).",
            tracking=True,
        )
        l10n_vn_invoice_symbol = fields.Char(
            string="Ky hieu",
            help="Vietnamese VAT invoice symbol (TT39 e.g. AA/24E, "
                 "TT78 e.g. C24TAA).",
            tracking=True,
        )
        l10n_vn_invoice_number = fields.Char(
            string="So hoa don GTGT",
            copy=False,
            readonly=True,
            help="Allocated from the per-(company, mau so, ky hieu) sequence "
                 "when the invoice is posted.",
        )

        @api.constrains("l10n_vn_invoice_template_code", "l10n_vn_invoice_symbol")
        def _check_l10n_vn_invoice_identity(self) -> None:
            for move in self:
                if move.move_type not in VAT_INVOICE_TYPES:
                    continue
                if not move.l10n_vn_invoice_template_code and not move.l10n_vn_invoice_symbol:
                    continue
                try:
                    invoice_sequence.validate_invoice_identity(
                        move.l10n_vn_invoice_template_code or "",
                        move.l10n_vn_invoice_symbol or "",
                    )
                except invoice_sequence.InvoiceFormatError as exc:
                    raise ValidationError(str(exc)) from exc

        def _l10n_vn_sequence_code(self) -> str:
            self.ensure_one()
            return invoice_sequence.make_sequence_code(
                self.company_id.id,
                self.l10n_vn_invoice_template_code or "",
                self.l10n_vn_invoice_symbol or "",
            )

        def _l10n_vn_allocate_invoice_number(self) -> None:
            self.ensure_one()
            if self.l10n_vn_invoice_number:
                return
            if self.move_type not in VAT_INVOICE_TYPES:
                return
            code = self._l10n_vn_sequence_code()
            ir_sequence = self.env["ir.sequence"].sudo()
            allocated = ir_sequence.next_by_code(code)
            if not allocated:
                raise UserError(
                    f"No ir.sequence with code {code!r}; create one to issue "
                    f"GTGT invoice numbers for this mau so + ky hieu."
                )
            self.l10n_vn_invoice_number = allocated

        def _post(self, soft: bool = True):
            posted = super()._post(soft=soft)
            for move in posted:
                if move.l10n_vn_invoice_template_code and move.l10n_vn_invoice_symbol:
                    move._l10n_vn_allocate_invoice_number()
            return posted
