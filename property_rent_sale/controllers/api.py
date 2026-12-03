# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
"""Mobile JSON API (v1).

Authentication: POST /api/v1/auth/login returns a short-lived access token and a long-lived
refresh token. Send the access token as ``Authorization: Bearer <token>``. When it expires,
POST /api/v1/auth/refresh with the refresh token to get a new pair (the old refresh token stops
working immediately). POST /api/v1/auth/logout ends the session.

Errors always look like: {"error": {"code": "...", "message": "..."}}
"""
import functools
import json
import logging
import math

from werkzeug.wrappers import Response

from odoo import fields, http
from odoo.exceptions import AccessDenied, AccessError, MissingError, UserError, ValidationError
from odoo.http import request

_logger = logging.getLogger(__name__)

API = '/api/v1'
INTENTS = ('rent', 'buy', 'info')
DEFAULT_LIMIT = 20
MAX_LIMIT = 50


# ---------------------------------------------------------------- helpers
class ApiError(Exception):
    def __init__(self, status, code, message, headers=None, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers or {}
        self.details = details


def _json(payload, status=200, headers=None):
    response = Response(json.dumps(payload, default=str, ensure_ascii=False),
                        status=status, content_type='application/json; charset=utf-8')
    response.headers['Cache-Control'] = 'no-store'
    for key, value in (headers or {}).items():
        response.headers[key] = value
    return response


def _error_response(err):
    body = {'error': {'code': err.code, 'message': err.message}}
    if err.details:
        body['error']['details'] = err.details
    return _json(body, err.status, err.headers)


def _api(func):
    """Turn exceptions into JSON error responses so the mobile app always gets a consistent shape."""
    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        try:
            result = func(self, *args, **kwargs)
            return result if isinstance(result, Response) else _json(result)
        except ApiError as err:
            return _error_response(err)
        except AccessDenied:
            return _error_response(ApiError(401, 'invalid_credentials', 'Invalid login or password.'))
        except AccessError:
            return _error_response(ApiError(403, 'forbidden', 'You do not have access to this resource.'))
        except MissingError:
            return _error_response(ApiError(404, 'not_found', 'The requested resource was not found.'))
        except (UserError, ValidationError) as err:
            return _error_response(ApiError(422, 'validation_error', str(err.args[0]) if err.args else 'Invalid request.'))
        except Exception:
            _logger.exception('Property API error on %s', request.httprequest.path)
            return _error_response(ApiError(500, 'server_error', 'Unexpected server error.'))
    return wrapper


def _body():
    raw = request.httprequest.get_data(cache=True) or b''
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        raise ApiError(400, 'invalid_json', 'Request body must be valid JSON.')
    if not isinstance(data, dict):
        raise ApiError(400, 'invalid_json', 'Request body must be a JSON object.')
    return data


def _bearer_token():
    header = request.httprequest.headers.get('Authorization', '')
    if not header.startswith('Bearer '):
        return None
    return header[7:].strip() or None


def _require_user():
    """Return (user_sudo, env_as_user) for a valid access token, or raise 401."""
    raw = _bearer_token()
    if not raw:
        raise ApiError(401, 'missing_token', 'Send Authorization: Bearer <access_token>.',
                       {'WWW-Authenticate': 'Bearer'})
    token = request.env['property.api.token'].sudo()._find_valid(raw, 'access')
    if not token:
        raise ApiError(401, 'invalid_token', 'Access token is invalid or expired. Refresh it or log in again.',
                       {'WWW-Authenticate': 'Bearer error="invalid_token"'})
    user = token.user_id.sudo()
    return user, request.env(user=user.id)


def _to_int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _base_url():
    return request.env['ir.config_parameter'].sudo().get_str(
        'web.base.url', request.httprequest.host_url.rstrip('/')).rstrip('/')


def _image_url(model, record_id, field='image_1920'):
    return f'{_base_url()}/web/image/{model}/{record_id}/{field}'


def _money_or_none(prop, value, purposes):
    return value if prop.usage in purposes else None


def _card(prop):
    return {
        'id': prop.id,
        'ref': prop.ref,
        'name': prop.name,
        'purpose': prop.usage,
        'type': {'id': prop.type_id.id, 'name': prop.type_id.name} if prop.type_id else None,
        'district': prop.district or '',
        'city': prop.city or '',
        'street': prop.street or '',
        'bedrooms': prop.bedrooms,
        'bathrooms': prop.bathrooms,
        'area': prop.area,
        'floor': prop.floor,
        'furnished': prop.furnished,
        'parking': prop.parking,
        'rent_price': _money_or_none(prop, prop.rent_price, ('rent', 'both')),
        'sale_price': _money_or_none(prop, prop.sale_price, ('sale', 'both')),
        'currency': prop.currency_id.name,
        'state': prop.state,
        'is_featured': prop.is_featured,
        'listed_date': prop.listed_date,
        'latitude': prop.latitude or None,
        'longitude': prop.longitude or None,
        'cover_image': _image_url('property.property', prop.id) if prop.image_1920 else None,
        'web_url': f'{_base_url()}{prop.website_url}',
    }


def _detail(prop):
    data = _card(prop)
    agent = prop.sudo().agent_id
    photos = []
    if prop.image_1920:
        photos.append({'id': 0, 'url': _image_url('property.property', prop.id)})
    photos += [{'id': img.id, 'url': _image_url('property.image', img.id, 'image')}
               for img in prop.image_ids]
    data.update({
        'description': prop.description or '',
        'year_built': prop.year_built or None,
        'amenities': [{'id': a.id, 'name': a.name} for a in prop.amenity_ids],
        'photos': photos,
        'agent': {'id': agent.id, 'name': agent.name, 'phone': agent.phone or '',
                  'email': agent.email or ''} if agent else None,
        'price_per_m2': round(prop.sale_price / prop.area, 2) if prop.sale_price and prop.area else None,
    })
    return data


def _lease_card(contract):
    return {
        'id': contract.id,
        'reference': contract.name,
        'property': {'id': contract.property_id.id, 'name': contract.property_id.name,
                     'district': contract.property_id.district or ''},
        'start_date': contract.start_date,
        'end_date': contract.end_date,
        'rent_amount': contract.rent_amount,
        'deposit_amount': contract.deposit_amount,
        'billing_frequency': contract.payment_frequency,
        'currency': contract.currency_id.name,
        'state': contract.state,
        'termination_date': contract.termination_date or None,
    }


def _maintenance_card(req):
    return {
        'id': req.id,
        'reference': req.ref,
        'subject': req.name,
        'description': req.description or '',
        'priority': req.priority,
        'state': req.state,
        'property': {'id': req.property_id.id, 'name': req.property_id.name},
        'lease_id': req.contract_id.id or None,
        'requested_on': req.date_request,
        'completed_on': req.date_done or None,
    }


def _sort_order(sort, price_field):
    return {
        'price_asc': f'{price_field} asc, id desc',
        'price_desc': f'{price_field} desc, id desc',
        'area_desc': 'area desc, id desc',
        'area_asc': 'area asc, id desc',
        'oldest': 'listed_date asc, id asc',
    }.get(sort, 'listed_date desc, id desc')


def _token_payload(pair, user):
    return {
        'token_type': 'Bearer',
        'access_token': pair['access'],
        'expires_in': pair['access_ttl'],
        'refresh_token': pair['refresh'],
        'refresh_expires_in': pair['refresh_ttl'],
        'user': {'id': user.id, 'name': user.name, 'email': user.email or user.login,
                 'partner_id': user.partner_id.id},
    }


class PropertyApi(http.Controller):

    # ================================================================ auth
    @http.route(f'{API}/auth/login', type='http', auth='public', methods=['POST'], csrf=False)
    @_api
    def login(self, **kw):
        data = _body()
        login = (data.get('login') or '').strip()
        password = data.get('password') or ''
        if not login or not password:
            raise ApiError(400, 'missing_fields', 'login and password are required.')
        credential = {'type': 'password', 'login': login, 'password': password}
        # interactive=False: no session cookie, no browser prompts. Odoo applies its own
        # login cooldown after repeated failures.
        auth_info = request.env['res.users'].sudo().authenticate(credential, {'interactive': False})
        user = request.env['res.users'].sudo().browse(auth_info['uid'])
        pair = request.env['property.api.token'].sudo()._issue(
            user, device=(data.get('device') or '').strip()[:120])
        return _token_payload(pair, user)

    @http.route(f'{API}/auth/refresh', type='http', auth='public', methods=['POST'], csrf=False)
    @_api
    def refresh(self, **kw):
        data = _body()
        raw = (data.get('refresh_token') or '').strip()
        if not raw:
            raise ApiError(400, 'missing_fields', 'refresh_token is required.')
        Token = request.env['property.api.token'].sudo()
        token = Token._find(raw, 'refresh')
        user = token.user_id.sudo() if token else None
        pair, reason = Token._rotate(raw)
        if reason == 'invalid':
            raise ApiError(401, 'invalid_refresh_token', 'Refresh token is not valid. Log in again.')
        if reason == 'expired':
            raise ApiError(401, 'refresh_token_expired', 'Session expired. Log in again.')
        if reason == 'reused':
            raise ApiError(401, 'refresh_token_reused',
                           'This session was closed for your security. Log in again.')
        return _token_payload(pair, user)

    @http.route(f'{API}/auth/logout', type='http', auth='public', methods=['POST'], csrf=False)
    @_api
    def logout(self, **kw):
        data = _body()
        Token = request.env['property.api.token'].sudo()
        token = Token._find(_bearer_token()) or Token._find((data.get('refresh_token') or '').strip())
        if not token:
            raise ApiError(401, 'invalid_token', 'No active session was found for these tokens.')
        Token._revoke_family(token.family)
        return {'ok': True}

    @http.route(f'{API}/auth/me', type='http', auth='public', methods=['GET'], csrf=False)
    @_api
    def me(self, **kw):
        user, _env = _require_user()
        return {'user': {'id': user.id, 'name': user.name, 'email': user.email or user.login,
                         'partner_id': user.partner_id.id}}

    # ============================================================ public
    @http.route(f'{API}/home', type='http', auth='public', methods=['GET'], csrf=False)
    @_api
    def home(self, **kw):
        Property = request.env['property.property'].sudo()
        published = Property.search(Property._published_domain(), order='listed_date desc, id desc')
        featured = published.filtered('is_featured')[:6] or published[:6]
        by_district = {}
        for prop in published:
            if prop.district:
                by_district.setdefault(prop.district, []).append(prop)
        areas = []
        for name, props in sorted(by_district.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            cover = next((p for p in props if p.image_1920), props[0])
            areas.append({'name': name, 'count': len(props),
                          'image': _image_url('property.property', cover.id) if cover.image_1920 else None})
        types = []
        for ptype in request.env['property.type'].sudo().search([]):
            count = Property.search_count(Property._published_domain() + [('type_id', '=', ptype.id)])
            if count:
                types.append({'id': ptype.id, 'name': ptype.name, 'count': count})
        return {
            'welcome': {'title': f'Welcome to {request.env["property.site.setting"].get_site().brand_name or request.env.company.name}',
                        'message': 'Find a home to rent, a property to buy, or list yours.'},
            'counts': {
                'all': len(published),
                'rent': len(published.filtered(lambda p: p.usage in ('rent', 'both'))),
                'sale': len(published.filtered(lambda p: p.usage in ('sale', 'both'))),
                'areas': len(areas),
            },
            'featured': [_card(p) for p in featured],
            'latest': [_card(p) for p in published[:8]],
            'areas': areas[:8],
            'types': types,
        }

    @http.route(f'{API}/property-types', type='http', auth='public', methods=['GET'], csrf=False)
    @_api
    def property_types(self, **kw):
        return {'data': [{'id': t.id, 'name': t.name}
                         for t in request.env['property.type'].sudo().search([])]}

    @http.route(f'{API}/amenities', type='http', auth='public', methods=['GET'], csrf=False)
    @_api
    def amenities(self, **kw):
        return {'data': [{'id': a.id, 'name': a.name}
                         for a in request.env['property.amenity'].sudo().search([])]}

    @http.route(f'{API}/districts', type='http', auth='public', methods=['GET'], csrf=False)
    @_api
    def districts(self, **kw):
        Property = request.env['property.property'].sudo()
        names = sorted({d for d in Property.search(Property._published_domain()).mapped('district') if d})
        return {'data': names}

    @http.route(f'{API}/properties', type='http', auth='public', methods=['GET'], csrf=False)
    @_api
    def properties(self, **kw):
        page = max(_to_int(kw.get('page'), 1), 1)
        limit = min(max(_to_int(kw.get('limit'), DEFAULT_LIMIT), 1), MAX_LIMIT)
        amenities = [int(v) for v in request.httprequest.args.getlist('amenity') if v.isdigit()]
        Property = request.env['property.property'].sudo()
        domain, price_field = Property._search_domain_from_params(kw, amenities)
        total = Property.search_count(domain)
        records = Property.search(domain, limit=limit, offset=(page - 1) * limit,
                                  order=_sort_order(kw.get('sort'), price_field))
        return {
            'data': [_card(p) for p in records],
            'meta': {'page': page, 'limit': limit, 'total': total,
                     'pages': max(1, math.ceil(total / limit))},
        }

    @http.route(f'{API}/properties/<int:property_id>', type='http', auth='public', methods=['GET'], csrf=False)
    @_api
    def property_detail(self, property_id, **kw):
        prop = request.env['property.property'].sudo().browse(property_id).exists()
        if not prop or not prop.is_published or not prop.active:
            raise ApiError(404, 'not_found', 'Property not found.')
        return {'data': _detail(prop)}

    @http.route(f'{API}/inquiries', type='http', auth='public', methods=['POST'], csrf=False)
    @_api
    def create_inquiry(self, **kw):
        data = _body()
        errors = {}
        prop = request.env['property.property'].sudo().browse(_to_int(data.get('property_id'), 0)).exists()
        if not prop or not prop.is_published or not prop.active:
            raise ApiError(404, 'not_found', 'Property not found.')
        name = (data.get('name') or '').strip()
        email = (data.get('email') or '').strip()
        if not name:
            errors['name'] = 'Name is required.'
        if '@' not in email:
            errors['email'] = 'A valid email is required.'
        intent = data.get('intent') or 'info'
        if intent not in INTENTS:
            errors['intent'] = 'intent must be one of: rent, buy, info.'
        preferred_date = False
        if data.get('preferred_date'):
            try:
                preferred_date = fields.Date.to_date(data['preferred_date'])
            except (ValueError, TypeError):
                errors['preferred_date'] = 'Use the format YYYY-MM-DD.'
        if errors:
            raise ApiError(422, 'validation_error', 'Please correct the highlighted fields.', details=errors)
        partner_id = False
        token = request.env['property.api.token'].sudo()._find_valid(_bearer_token(), 'access')
        if token:
            partner_id = token.user_id.sudo().partner_id.id
        inquiry = request.env['property.inquiry'].sudo().create({
            'name': name,
            'email': email,
            'phone': (data.get('phone') or '').strip(),
            'message': (data.get('message') or '').strip(),
            'property_id': prop.id,
            'intent': intent,
            'preferred_date': preferred_date or False,
            'partner_id': partner_id or False,
            'source': 'app',
        })
        reference = inquiry.contract_id.name or inquiry.sale_id.name or None
        return _json({'data': {'id': inquiry.id, 'reference': reference,
                               'message': 'Your request was received. Our team will contact you.'}}, 201)

    @http.route(f'{API}/listing-requests', type='http', auth='public', methods=['POST'], csrf=False)
    @_api
    def create_listing_request(self, **kw):
        data = _body()
        errors = {}
        name = (data.get('name') or '').strip()
        email = (data.get('email') or '').strip()
        if not name:
            errors['name'] = 'Name is required.'
        if '@' not in email:
            errors['email'] = 'A valid email is required.'
        purpose = data.get('purpose') or 'rent'
        if purpose not in ('rent', 'sale'):
            errors['purpose'] = 'purpose must be rent or sale.'
        if errors:
            raise ApiError(422, 'validation_error', 'Please correct the highlighted fields.', details=errors)
        request_rec = request.env['property.listing.request'].sudo().create({
            'name': name,
            'email': email,
            'phone': (data.get('phone') or '').strip(),
            'purpose': purpose,
            'type_id': _to_int(data.get('type_id')) or False,
            'city': (data.get('city') or '').strip(),
            'district': (data.get('district') or '').strip(),
            'area': float(data.get('area') or 0),
            'expected_price': float(data.get('expected_price') or 0),
            'message': (data.get('message') or '').strip(),
        })
        return _json({'data': {'id': request_rec.id, 'message': 'Your listing request was received.'}}, 201)

    # ============================================================ tenant
    @http.route(f'{API}/me/leases', type='http', auth='public', methods=['GET'], csrf=False)
    @_api
    def my_leases(self, **kw):
        user, _env = _require_user()
        contracts = request.env['property.contract'].sudo().search(
            [('tenant_id', '=', user.partner_id.id)], order='start_date desc, id desc')
        return {'data': [_lease_card(c) for c in contracts]}

    @http.route(f'{API}/me/leases/<int:lease_id>', type='http', auth='public', methods=['GET'], csrf=False)
    @_api
    def my_lease_detail(self, lease_id, **kw):
        user, _env = _require_user()
        contract = self._own_lease(user, lease_id)
        schedule = []
        for line in contract.schedule_ids.sorted('sequence'):
            invoice = line.invoice_id
            schedule.append({
                'sequence': line.sequence,
                'period_start': line.period_start,
                'period_end': line.period_end,
                'due_date': line.due_date,
                'amount': line.amount,
                'status': line.state,
                'invoice': {'id': invoice.id, 'number': invoice.name,
                            'payment_state': invoice.payment_state} if invoice else None,
            })
        data = _lease_card(contract)
        data['schedule'] = schedule
        data['notes'] = contract.notes or ''
        return {'data': data}

    @http.route(f'{API}/me/maintenance', type='http', auth='public', methods=['GET', 'POST'], csrf=False)
    @_api
    def my_maintenance(self, **kw):
        user, _env = _require_user()
        Maintenance = request.env['property.maintenance'].sudo()
        if request.httprequest.method == 'GET':
            requests_ = Maintenance.search([('partner_id', '=', user.partner_id.id)], order='id desc')
            return {'data': [_maintenance_card(r) for r in requests_]}
        data = _body()
        contract = self._own_lease(user, _to_int(data.get('lease_id'), 0))
        subject = (data.get('subject') or '').strip()
        if not subject:
            raise ApiError(422, 'validation_error', 'Please correct the highlighted fields.',
                           details={'subject': 'Subject is required.'})
        priority = str(data.get('priority', '1'))
        if priority not in ('0', '1', '2', '3'):
            raise ApiError(422, 'validation_error', 'Please correct the highlighted fields.',
                           details={'priority': 'priority must be 0 (low) to 3 (urgent).'})
        new_request = Maintenance.create({
            'name': subject,
            'description': (data.get('description') or '').strip(),
            'priority': priority,
            'property_id': contract.property_id.id,
            'contract_id': contract.id,
            'partner_id': user.partner_id.id,
        })
        return _json({'data': _maintenance_card(new_request)}, 201)

    @http.route(f'{API}/me/favorites', type='http', auth='public', methods=['GET'], csrf=False)
    @_api
    def my_favorites(self, **kw):
        user, _env = _require_user()
        favorites = request.env['property.favorite'].sudo().search(
            [('partner_id', '=', user.partner_id.id)])
        props = favorites.mapped('property_id').filtered(lambda p: p.is_published and p.active)
        return {'data': [_card(p) for p in props]}

    @http.route(f'{API}/me/favorites/<int:property_id>', type='http', auth='public',
                methods=['PUT', 'DELETE'], csrf=False)
    @_api
    def my_favorite(self, property_id, **kw):
        user, _env = _require_user()
        Favorite = request.env['property.favorite'].sudo()
        existing = Favorite.search([('partner_id', '=', user.partner_id.id),
                                    ('property_id', '=', property_id)], limit=1)
        if request.httprequest.method == 'DELETE':
            existing.unlink()
            return {'ok': True, 'saved': False}
        prop = request.env['property.property'].sudo().browse(property_id).exists()
        if not prop or not prop.is_published or not prop.active:
            raise ApiError(404, 'not_found', 'Property not found.')
        if existing:
            return {'ok': True, 'saved': True}
        Favorite.create({'partner_id': user.partner_id.id, 'property_id': prop.id})
        return _json({'ok': True, 'saved': True}, 201)

    # ============================================================ helpers
    def _own_lease(self, user, lease_id):
        contract = request.env['property.contract'].sudo().browse(lease_id or 0).exists()
        if not contract or contract.tenant_id != user.partner_id:
            raise ApiError(404, 'not_found', 'Lease not found.')
        return contract
