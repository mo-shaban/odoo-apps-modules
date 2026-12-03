# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class PropertyListingRequest(models.Model):
    _name = 'property.listing.request'
    _description = 'Property Listing Request'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char('Owner Name', required=True, tracking=True)
    email = fields.Char('Email', required=True, tracking=True)
    phone = fields.Char('Phone')
    purpose = fields.Selection([('rent', 'For Rent'), ('sale', 'For Sale')],
                               string='Purpose', default='rent', required=True, tracking=True)
    type_id = fields.Many2one('property.type', string='Property Type')
    city = fields.Char('City')
    district = fields.Char('Area / District')
    area = fields.Float('Area (m²)')
    expected_price = fields.Monetary('Expected Price', currency_field='currency_id')
    currency_id = fields.Many2one(related='company_id.currency_id', readonly=True)
    company_id = fields.Many2one('res.company', required=True,
                                 default=lambda self: self.env.company)
    message = fields.Text('Details')
    state = fields.Selection(
        [('new', 'New'), ('contacted', 'Contacted'), ('listed', 'Listed'), ('closed', 'Closed')],
        default='new', required=True, tracking=True, index=True)

    def action_contacted(self):
        self.write({'state': 'contacted'})

    def action_listed(self):
        self.write({'state': 'listed'})

    def action_close(self):
        self.write({'state': 'closed'})
