# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class PropertyImage(models.Model):
    _name = 'property.image'
    _description = 'Property Photo'
    _order = 'sequence, id'

    property_id = fields.Many2one('property.property', string='Property', required=True,
                                  ondelete='cascade', index=True)
    name = fields.Char('Caption')
    sequence = fields.Integer(default=10)
    image = fields.Image('Photo', max_width=1920, max_height=1920, required=True)
