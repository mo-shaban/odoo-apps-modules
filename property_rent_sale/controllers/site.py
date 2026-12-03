# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from werkzeug.exceptions import NotFound

from odoo import http
from odoo.http import request


class PropertySite(http.Controller):

    @http.route('/p/<string:slug>', type='http', auth='public', website=True)
    def site_page(self, slug, **kw):
        page = request.env['property.site.page'].sudo().search(
            [('slug', '=', slug), ('active', '=', True)], limit=1)
        if not page:
            raise NotFound()
        return request.render('property_rent_sale.site_page', {
            'page': page,
            'main_object': page,
            'page_name': 'page',
        })
