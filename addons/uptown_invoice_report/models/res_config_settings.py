from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    uf_split_totals = fields.Boolean(
        related='company_id.uf_split_totals', readonly=False,
    )
    uf_label_purchases = fields.Char(
        related='company_id.uf_label_purchases', readonly=False,
    )
    uf_label_tax = fields.Char(
        related='company_id.uf_label_tax', readonly=False,
    )
    uf_label_labor = fields.Char(
        related='company_id.uf_label_labor', readonly=False,
    )
    uf_total_font_size = fields.Integer(
        related='company_id.uf_total_font_size', readonly=False,
    )
    uf_line_amount_mode = fields.Selection(
        related='company_id.uf_line_amount_mode', readonly=False,
    )
    uf_terms_font_size = fields.Float(
        related='company_id.uf_terms_font_size', readonly=False,
    )
