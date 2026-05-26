"""Odoo model extension that registers the Thong tu 200 chart template.

The actual seed lives in ``data/account.account.template.csv`` and
``data/account_chart_template_data.xml``; this module is loaded by Odoo at
addon install time so the chart template can resolve ``country_id`` and
custom hooks against the running registry. Outside the Odoo runtime (e.g.
under pytest), the file is intentionally inert — importing it only pulls
in ``chart_loader``, which has no Odoo dependencies.
"""

from __future__ import annotations

from . import chart_loader

try:  # pragma: no cover - exercised only inside an Odoo runtime
    from odoo import models
except ImportError:  # pragma: no cover - pytest path without Odoo installed
    models = None


if models is not None:  # pragma: no cover - executed by Odoo registry boot

    class VnTt200ChartTemplate(models.Model):
        _inherit = "account.chart.template"

        def _l10n_vn_vat_accounting_tt200_xml_id(self) -> str:
            return chart_loader.CHART_TEMPLATE_XML_ID
