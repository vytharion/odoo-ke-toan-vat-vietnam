"""Odoo extension that adds Vietnamese MST + address fields to ``res.partner``.

Format validation and checksum logic live in :mod:`partner_tax` so the
same contract can be exercised by pytest without booting an Odoo
registry. The model layer below only wires those helpers into Odoo
fields, an ``@api.constrains``, and a write-time normalizer that
rewrites loose input (``"01.0010 9106-001"``) into the canonical
``XXXXXXXXXX-YYY`` shape stored on the partner.
"""

from __future__ import annotations

from . import partner_tax

try:  # pragma: no cover - exercised only inside an Odoo runtime
    from odoo import api, fields, models
    from odoo.exceptions import ValidationError
except ImportError:  # pragma: no cover - pytest path without Odoo installed
    api = fields = models = None
    ValidationError = Exception


VN_COUNTRY_CODE = "VN"


if models is not None:  # pragma: no cover - executed by Odoo registry boot

    class VnResPartner(models.Model):
        _inherit = "res.partner"

        l10n_vn_mst = fields.Char(
            string="MST (Vietnam)",
            help="Vietnamese taxpayer identification number (ma so thue). "
                 "Accepts a 10-digit root MST or a 13-digit branch MST in "
                 "the XXXXXXXXXX-YYY shape.",
            tracking=True,
        )
        l10n_vn_mst_branch = fields.Char(
            string="MST branch suffix",
            compute="_compute_l10n_vn_mst_branch",
            store=True,
            help="The 3-digit branch ordinal extracted from the MST, or "
                 "empty when the MST identifies a parent legal entity.",
        )
        l10n_vn_district = fields.Char(
            string="Quan / Huyen",
            help="Vietnamese district (quan in urban, huyen in rural). "
                 "Stored as a free-text string; pair with res.country.state "
                 "for the province (tinh / thanh pho).",
        )
        l10n_vn_ward = fields.Char(
            string="Phuong / Xa",
            help="Vietnamese ward (phuong in urban, xa in rural, thi tran "
                 "for townships).",
        )

        @api.constrains("l10n_vn_mst")
        def _check_l10n_vn_mst(self) -> None:
            for partner in self:
                if not partner.l10n_vn_mst:
                    continue
                try:
                    partner_tax.validate_mst(partner.l10n_vn_mst)
                except partner_tax.MstFormatError as exc:
                    raise ValidationError(str(exc)) from exc

        @api.depends("l10n_vn_mst")
        def _compute_l10n_vn_mst_branch(self) -> None:
            for partner in self:
                partner.l10n_vn_mst_branch = partner._extract_mst_branch()

        def _extract_mst_branch(self):
            self.ensure_one()
            if not self.l10n_vn_mst:
                return False
            try:
                identity = partner_tax.validate_mst(self.l10n_vn_mst)
            except partner_tax.MstFormatError:
                return False
            return identity.branch or False

        def _l10n_vn_normalize_mst(self, raw):
            if not raw:
                return raw
            try:
                return partner_tax.validate_mst(raw).canonical
            except partner_tax.MstFormatError:
                return raw

        @api.model_create_multi
        def create(self, vals_list):
            for vals in vals_list:
                if vals.get("l10n_vn_mst"):
                    vals["l10n_vn_mst"] = self._l10n_vn_normalize_mst(
                        vals["l10n_vn_mst"]
                    )
            return super().create(vals_list)

        def write(self, vals):
            if "l10n_vn_mst" in vals and vals["l10n_vn_mst"]:
                vals["l10n_vn_mst"] = self._l10n_vn_normalize_mst(
                    vals["l10n_vn_mst"]
                )
            return super().write(vals)

        def l10n_vn_formatted_address(self) -> str:
            self.ensure_one()
            province = self.state_id.name if self.state_id else None
            return partner_tax.format_vn_address(
                street=self.street or None,
                ward=self.l10n_vn_ward or None,
                district=self.l10n_vn_district or None,
                province=province,
            )
