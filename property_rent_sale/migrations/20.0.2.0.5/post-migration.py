# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
"""Remove built-in brand names so every company uses its own name.

Only the brand names shipped in earlier versions are cleared. A name the administrator typed
themselves is kept.
"""
from odoo import SUPERUSER_ID, api

SHIPPED_NAMES = ('Nova Estates', 'Property Rent & Sale')


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    setting = env['property.site.setting'].get_site()
    if setting.brand_name in SHIPPED_NAMES:
        setting.brand_name = False
