# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
"""Nova Estates theme: move existing sites to the new palette and brand name.

Only values that still equal the previous defaults are changed, so colours or names an
administrator has chosen are kept.
"""
from odoo import SUPERUSER_ID, api

OLD_TO_NEW = {
    'primary_color': ('#1f4fd8', '#142C3D'),
    'accent_color': ('#0e9c88', '#23856D'),
    'sale_color': ('#c8891b', '#C5A46D'),
    'navy_color': ('#14286b', '#142C3D'),
    'header_bg_color': ('#ffffff', '#FFFFFF'),
    'header_text_color': ('#1b2233', '#202B33'),
    'footer_bg_color': ('#14286b', '#142C3D'),
    'footer_text_color': ('#dfe6f5', '#E7E9EC'),
    'footer_link_color': ('#9fb8ff', '#C5A46D'),
}


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    setting = env['property.site.setting'].get_site()
    for field, (old, new) in OLD_TO_NEW.items():
        if (setting[field] or '').lower() == old:
            setting[field] = new
    if setting.brand_name in ('Property Rent & Sale', False, ''):
        setting.brand_name = 'Nova Estates'
