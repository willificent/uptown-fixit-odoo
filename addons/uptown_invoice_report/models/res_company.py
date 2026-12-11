from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    uf_split_totals = fields.Boolean(
        string="Split invoice totals",
        default=True,
        help="Show Purchases / Sales Tax / Labor as separate rows on the invoice.",
    )
    uf_label_purchases = fields.Char(
        string="Purchases row", default="Purchases",
        help="Row label for everything that carries sales tax. Clear it to hide the row.",
    )
    uf_label_tax = fields.Char(
        string="Sales tax row", default="Sales Tax",
        help="Row label for the tax amount. Clear it to hide the row.",
    )
    uf_label_labor = fields.Char(
        string="Labor row", default="Labor",
        help="Row label for everything that carries no tax. Clear it to hide the row.",
    )
    uf_line_amount_mode = fields.Selection(
        [
            ('hidden', "Don't show it"),
            ('untaxed', "Price × quantity"),
            ('taxed', "Price × quantity, plus tax"),
        ],
        string="Line amount column", default='hidden', required=True,
        help="What the last column of the line-item table shows. "
             "With one unit per line, 'Price × quantity' just repeats the unit price. "
             "'Plus tax' can differ by a cent from the invoice total, because Odoo rounds tax on the whole invoice.",
    )
    uf_total_font_size = fields.Integer(
        string="Total size (pt)", default=17,
        help="Font size of the Total row on the printed invoice. Body text is about 12pt.",
    )
    uf_terms_font_size = fields.Float(
        string="Terms text size (pt)", default=8.5,
        help="Font size of the terms and conditions block. Lower it if long terms spill to a second page.",
    )
