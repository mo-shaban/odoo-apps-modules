# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
"""Remove Odoo's default header "Home" item: the header now comes from Navigation & Footer Links."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    main_menu = env.ref('website.main_menu', raise_if_not_found=False)
    has_home_link = env['property.site.link'].search_count([('location', '=', 'header'), ('url', '=', '/property-home')])
    if main_menu and has_home_link:
        main_menu.child_id.filtered(lambda m: m.url == '/').sudo().unlink()
    env['property.site.seed'].seed()
