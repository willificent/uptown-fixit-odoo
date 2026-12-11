from odoo import api, fields, models


class FsmOrder(models.Model):
    _inherit = 'fsm.order'

    # OCA ships these three fields untracked, so a schedule change leaves no trace in
    # the chatter. Track them: a service call's hours are exactly the thing you need to
    # see a history of when something looks wrong later.
    scheduled_date_start = fields.Datetime(string="Scheduled Start (ETA)", tracking=True)
    scheduled_duration = fields.Float(
        tracking=True, help="Scheduled duration of the work in hours",
    )
    scheduled_date_end = fields.Datetime(string="Scheduled End", tracking=True)

    partner_id = fields.Many2one(
        'res.partner', string='Client',
        related='location_id.partner_id', store=True, readonly=True,
        help="Client of the service address, so the job list can show and group by client.",
    )
    client_address = fields.Char(
        string='Address', compute='_compute_client_address', store=True,
        help="Street, city, state and ZIP of the service address.",
    )

    @api.depends('location_id', 'location_id.partner_id')
    def _compute_client_address(self):
        for order in self:
            p = order.location_id.partner_id
            if not p:
                order.client_address = False
                continue
            parts = [p.street, p.street2, p.city, p.state_id.code, p.zip]
            order.client_address = ', '.join(x for x in parts if x) or False
