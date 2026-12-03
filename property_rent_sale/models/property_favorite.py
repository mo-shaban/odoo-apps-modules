# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class PropertyFavorite(models.Model):
    _name = 'property.favorite'
    _description = 'Saved Property'
    _order = 'id desc'

    _partner_property_unique = models.Constraint(
        'UNIQUE(partner_id, property_id)', 'This property is already in favourites.')

    partner_id = fields.Many2one('res.partner', required=True, ondelete='cascade', index=True)
    property_id = fields.Many2one('property.property', required=True, ondelete='cascade', index=True)
