# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
"""Remove blue from the website colours.

Any colour setting that is still blue (for example an earlier default such as #1f4fd8) is
replaced with the Nova palette value for that setting. Other colours chosen by the
administrator are kept.
"""
from odoo import SUPERUSER_ID, api

NOVA_DEFAULTS = {
    'primary_color': '#142C3D', 'accent_color': '#23856D', 'sale_color': '#C5A46D',
    'navy_color': '#142C3D', 'header_bg_color': '#FFFFFF', 'header_text_color': '#202B33',
    'footer_bg_color': '#142C3D', 'footer_text_color': '#E7E9EC', 'footer_link_color': '#C5A46D',
}


def _is_blue(hex_value):
    try:
        r, g, b = (int(hex_value[i:i + 2], 16) for i in (1, 3, 5))
    except (TypeError, ValueError, IndexError):
        return False
    return b > 120 and b > r + 60 and b > g + 20


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    setting = env['property.site.setting'].get_site()
    for field, nova in NOVA_DEFAULTS.items():
        if _is_blue(setting[field] or ''):
            setting[field] = nova
