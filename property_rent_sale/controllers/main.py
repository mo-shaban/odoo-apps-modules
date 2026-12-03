# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from collections import defaultdict
from datetime import timedelta

from werkzeug.exceptions import NotFound

from odoo import fields, http
from odoo.http import request

PROPERTIES_PER_PAGE = 12
INTENTS = ('rent', 'buy', 'info')
FURNISHING = ('furnished', 'semi', 'unfurnished')


class PropertyWebsite(http.Controller):

    # ---------- helpers ----------
    def _number(self, value):
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return 0.0

    def _base_domain(self):
        return request.env['property.property']._published_domain()

    def _search_domain(self, post):
        amenities = [int(v) for v in request.httprequest.args.getlist('amenity') if v.isdigit()]
        return request.env['property.property']._search_domain_from_params(post, amenities) + (amenities,)

    def _order(self, sort, price_field):
        return {
            'price_asc': f'{price_field} asc, id desc',
            'price_desc': f'{price_field} desc, id desc',
            'area_desc': 'area desc, id desc',
            'area_asc': 'area asc, id desc',
            'oldest': 'listed_date asc, id asc',
        }.get(sort, 'listed_date desc, id desc')

    def _agent_card(self, prop):
        agent = prop.sudo().agent_id
        if not agent:
            return None
        return {'id': agent.id, 'name': agent.name, 'phone': agent.phone or '',
                'email': agent.email or ''}

    def _map_url(self, prop):
        if not (prop.latitude or prop.longitude):
            return False
        lat, lon = prop.latitude, prop.longitude
        d = 0.012
        return ('https://www.openstreetmap.org/export/embed.html?'
                f'bbox={lon - d},{lat - d},{lon + d},{lat + d}&layer=mapnik&marker={lat},{lon}')

    # ---------- home page ----------
    @http.route(['/property-home'], type='http', auth='public', website=True, sitemap=True)
    def home(self, **kw):
        Property = request.env['property.property']
        base = self._base_domain()
        published = Property.search(base, order='listed_date desc, id desc')

        featured = published.filtered('is_featured')[:6] or published[:6]
        latest = published[:8]

        by_district = defaultdict(list)
        for prop in published:
            if prop.district:
                by_district[prop.district].append(prop)
        areas = []
        for name, props in sorted(by_district.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            cover = next((p for p in props if p.image_1920), props[0])
            areas.append({'name': name, 'count': len(props), 'prop': cover})

        types = []
        for ptype in request.env['property.type'].search([]):
            count = Property.search_count(base + [('type_id', '=', ptype.id)])
            if count:
                types.append({'record': ptype, 'count': count})

        agents = {}
        for prop in published:
            if prop.agent_id:
                entry = agents.setdefault(prop.agent_id.id, {
                    'name': prop.sudo().agent_id.name, 'phone': prop.sudo().agent_id.phone or '',
                    'email': prop.sudo().agent_id.email or '', 'count': 0})
                entry['count'] += 1

        counts = {
            'all': len(published),
            'rent': len(published.filtered(lambda p: p.usage in ('rent', 'both'))),
            'sale': len(published.filtered(lambda p: p.usage in ('sale', 'both'))),
            'areas': len(areas),
        }
        user = request.env.user
        return request.render('property_rent_sale.home_page', {
            'user_name': False if user._is_public() else user.name,
            'company_name': request.env['property.site.setting'].get_site().brand_name or request.env.company.name,
            'featured': featured,
            'latest': latest,
            'areas': areas[:8],
            'types': types,
            'agents': sorted(agents.values(), key=lambda a: -a['count'])[:3],
            'counts': counts,
            'property_types': request.env['property.type'].search([]),
            'districts': sorted(by_district.keys()),
            'page_name': 'home',
        })

    # ---------- listing ----------
    @http.route(['/properties', '/properties/page/<int:page>'], type='http', auth='public',
                website=True, sitemap=True)
    def properties(self, page=1, **post):
        Property = request.env['property.property']
        domain, price_field, amenities = self._search_domain(post)
        base = self._base_domain()
        counts = {
            'all': Property.search_count(base),
            'rent': Property.search_count(base + [('usage', 'in', ('rent', 'both'))]),
            'sale': Property.search_count(base + [('usage', 'in', ('sale', 'both'))]),
        }
        total = Property.search_count(domain)
        url_args = {k: v for k, v in post.items() if v and k != 'page'}
        if amenities:
            url_args['amenity'] = amenities
        pager = request.env.website.pager(url='/properties', url_args=url_args,
                                          total=total, page=page, step=PROPERTIES_PER_PAGE)
        properties = Property.search(domain, limit=PROPERTIES_PER_PAGE, offset=pager['offset'],
                                     order=self._order(post.get('sort'), price_field))
        map_prop = properties.filtered(lambda p: p.latitude or p.longitude)[:1]
        districts = sorted({d for d in Property.search(base).mapped('district') if d})
        return request.render('property_rent_sale.properties_page', {
            'properties': properties,
            'property_types': request.env['property.type'].search([]),
            'amenities': request.env['property.amenity'].search([]),
            'districts': districts,
            'selected_amenities': amenities,
            'filters': post,
            'counts': counts,
            'total': total,
            'pager': pager,
            'view': 'grid' if post.get('view') == 'grid' else 'list',
            'map_url': self._map_url(map_prop) if map_prop else False,
            'map_title': map_prop.district or map_prop.name if map_prop else '',
            'page_name': 'properties',
        })

    # ---------- property page ----------
    @http.route('/properties/<model("property.property"):prop>', type='http', auth='public',
                website=True, sitemap=False)
    def property_detail(self, prop, **kw):
        if not prop.is_published or not prop.active:
            raise NotFound()
        similar_domain = self._base_domain() + [('id', '!=', prop.id)]
        if prop.type_id:
            similar_domain.append(('type_id', '=', prop.type_id.id))
        similar = request.env['property.property'].search(similar_domain, limit=4,
                                                          order='listed_date desc, id desc')
        intent = kw.get('intent') if kw.get('intent') in INTENTS else None
        photos = [prop.image_1920] if prop.image_1920 else []
        return request.render('property_rent_sale.property_detail_page', {
            'property': prop,
            'main_object': prop,
            'photos': prop.image_ids,
            'similar': similar,
            'intent': intent,
            'agent': self._agent_card(prop),
            'map_url': self._map_url(prop),
            'price_per_m2': (prop.sale_price / prop.area) if prop.sale_price and prop.area else 0,
            'inquiry_sent': kw.get('inquiry') == 'sent',
            'inquiry_error': kw.get('error'),
            'page_name': 'property',
        })

    @http.route('/properties/<int:property_id>/inquiry', type='http', auth='public',
                website=True, methods=['POST'])
    def property_inquiry(self, property_id, **post):
        prop = request.env['property.property'].sudo().browse(property_id).exists()
        if not prop or not prop.is_published or not prop.active:
            raise NotFound()
        name = (post.get('name') or '').strip()
        email = (post.get('email') or '').strip()
        if not name or '@' not in email:
            return request.redirect(f'/properties/{prop.id}?error=missing#enquiry')
        intent = post.get('intent') if post.get('intent') in INTENTS else 'info'
        try:
            preferred_date = fields.Date.to_date(post.get('preferred_date') or None)
        except (ValueError, TypeError):
            preferred_date = False
        request.env['property.inquiry'].sudo().create({
            'name': name,
            'email': email,
            'phone': (post.get('phone') or '').strip(),
            'message': (post.get('message') or '').strip(),
            'property_id': prop.id,
            'intent': intent,
            'preferred_date': preferred_date or False,
            'source': 'website',
        })
        return request.redirect(f'/properties/{prop.id}?inquiry=sent#enquiry')

    # ---------- list your property ----------
    @http.route('/list-your-property', type='http', auth='public', website=True, sitemap=True)
    def list_property_form(self, **kw):
        return request.render('property_rent_sale.list_property_page', {
            'property_types': request.env['property.type'].search([]),
            'sent': kw.get('sent') == '1',
            'error': kw.get('error'),
            'page_name': 'list',
        })

    @http.route('/list-your-property/submit', type='http', auth='public', website=True,
                methods=['POST'])
    def list_property_submit(self, **post):
        name = (post.get('name') or '').strip()
        email = (post.get('email') or '').strip()
        if not name or '@' not in email:
            return request.redirect('/list-your-property?error=missing')
        purpose = post.get('purpose') if post.get('purpose') in ('rent', 'sale') else 'rent'
        type_id = int(post['type_id']) if (post.get('type_id') or '').isdigit() else False
        request.env['property.listing.request'].sudo().create({
            'name': name,
            'email': email,
            'phone': (post.get('phone') or '').strip(),
            'purpose': purpose,
            'type_id': type_id,
            'city': (post.get('city') or '').strip(),
            'district': (post.get('district') or '').strip(),
            'area': self._number(post.get('area')),
            'expected_price': self._number(post.get('expected_price')),
            'message': (post.get('message') or '').strip(),
        })
        return request.redirect('/list-your-property?sent=1')
