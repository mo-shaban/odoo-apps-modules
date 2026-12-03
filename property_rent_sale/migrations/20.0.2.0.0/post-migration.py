# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
"""Version 2: header menu and footer are managed from the backend.

- Removes the old hard-coded "Properties" menu item (now created from Navigation links).
- Creates the starter content (settings, links, pages) on existing databases.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    old_menu = env.ref('property_rent_sale.website_menu_properties', raise_if_not_found=False)
    if old_menu:
        old_menu.unlink()
    env['property.site.seed'].seed()
