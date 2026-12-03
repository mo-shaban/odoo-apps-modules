# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.tests import HttpCase, tagged

PASSWORD = 'api-pass-123'


@tagged('post_install', '-at_install')
class TestPropertyApi(HttpCase):

    def setUp(self):
        super().setUp()
        today = fields.Date.context_today(self.env['property.contract'])
        portal = self.env.ref('base.group_portal')
        self.tenant = self.env['res.users'].create({
            'name': 'Api Tenant', 'login': 'api_tenant_rs@example.com', 'password': PASSWORD,
            'group_ids': [(6, 0, [portal.id])]})
        other_partner = self.env['res.partner'].create({'name': 'Other Tenant'})
        self.prop_own = self.env['property.property'].create({
            'name': 'API Own Flat', 'usage': 'rent', 'rent_price': 1500, 'district': 'Api District',
            'is_published': True})
        self.prop_hidden = self.env['property.property'].create({
            'name': 'API Hidden Flat', 'usage': 'rent', 'rent_price': 999, 'is_published': False})
        self.prop_sale = self.env['property.property'].create({
            'name': 'API Sale Villa', 'usage': 'sale', 'sale_price': 800000, 'district': 'Api District',
            'is_published': True})
        self.lease_own = self.env['property.contract'].create({
            'property_id': self.prop_own.id, 'tenant_id': self.tenant.partner_id.id,
            'rent_amount': 1500, 'start_date': today - relativedelta(months=1),
            'end_date': today + relativedelta(months=11)})
        self.lease_own.action_start()
        self.prop_other = self.env['property.property'].create({
            'name': 'API Other Flat', 'usage': 'rent', 'rent_price': 1600, 'is_published': True})
        self.lease_other = self.env['property.contract'].create({
            'property_id': self.prop_other.id, 'tenant_id': other_partner.id,
            'rent_amount': 1600, 'start_date': today - relativedelta(months=1),
            'end_date': today + relativedelta(months=11)})
        self.lease_other.action_start()

    # ---------- helpers ----------
    def _api(self, method, path, payload=None, token=None):
        headers = {'Accept': 'application/json'}
        if token:
            headers['Authorization'] = f'Bearer {token}'
        return self.url_open(f'/api/v1{path}', json=payload, headers=headers, method=method)

    def _login(self, login=None, password=PASSWORD):
        response = self._api('POST', '/auth/login',
                             {'login': login or self.tenant.login, 'password': password, 'device': 'test'})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    # ---------- authentication ----------
    def test_login_rejects_wrong_password(self):
        response = self._api('POST', '/auth/login', {'login': self.tenant.login, 'password': 'nope'})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['error']['code'], 'invalid_credentials')

    def test_login_requires_fields(self):
        response = self._api('POST', '/auth/login', {'login': self.tenant.login})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error']['code'], 'missing_fields')

    def test_protected_endpoint_requires_token(self):
        response = self._api('GET', '/auth/me')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['error']['code'], 'missing_token')

    def test_login_then_me(self):
        tokens = self._login()
        self.assertEqual(tokens['token_type'], 'Bearer')
        self.assertTrue(tokens['access_token'] and tokens['refresh_token'])
        me = self._api('GET', '/auth/me', token=tokens['access_token']).json()
        self.assertEqual(me['user']['id'], self.tenant.id)

    def test_refresh_rotates_and_reuse_closes_session(self):
        first = self._login()
        rotated = self._api('POST', '/auth/refresh', {'refresh_token': first['refresh_token']})
        self.assertEqual(rotated.status_code, 200, rotated.text)
        second = rotated.json()
        self.assertNotEqual(second['refresh_token'], first['refresh_token'])
        # the new access token works
        self.assertEqual(self._api('GET', '/auth/me', token=second['access_token']).status_code, 200)
        # the old access token was retired by the rotation
        self.assertEqual(self._api('GET', '/auth/me', token=first['access_token']).status_code, 401)
        # re-using the old refresh token is treated as theft: the whole session is closed
        reused = self._api('POST', '/auth/refresh', {'refresh_token': first['refresh_token']})
        self.assertEqual(reused.status_code, 401)
        self.assertEqual(reused.json()['error']['code'], 'refresh_token_reused')
        self.assertEqual(self._api('GET', '/auth/me', token=second['access_token']).status_code, 401)

    def test_refresh_rejects_unknown_token(self):
        response = self._api('POST', '/auth/refresh', {'refresh_token': 'not-a-real-token'})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['error']['code'], 'invalid_refresh_token')

    def test_logout_revokes_session(self):
        tokens = self._login()
        self.assertEqual(self._api('POST', '/auth/logout', {}, token=tokens['access_token']).status_code, 200)
        self.assertEqual(self._api('GET', '/auth/me', token=tokens['access_token']).status_code, 401)
        self.assertEqual(self._api('POST', '/auth/refresh', {'refresh_token': tokens['refresh_token']}).status_code, 401)

    # ---------- public catalogue ----------
    def test_listing_shows_only_published(self):
        data = self._api('GET', '/properties?limit=50').json()
        names = [p['name'] for p in data['data']]
        self.assertIn('API Sale Villa', names)
        self.assertNotIn('API Own Flat', names)  # leased properties are not offered publicly
        self.assertNotIn('API Hidden Flat', names)
        self.assertEqual(data['meta']['limit'], 50)

    def test_listing_filters_and_pagination(self):
        rent = self._api('GET', '/properties?usage=rent&limit=50').json()
        self.assertTrue(all(p['purpose'] in ('rent', 'both') for p in rent['data']))
        by_district = self._api('GET', '/properties?district=Api%20District').json()
        self.assertEqual([p['name'] for p in by_district['data']], ['API Sale Villa'])
        paged = self._api('GET', '/properties?limit=1&page=1').json()
        self.assertEqual(len(paged['data']), 1)
        self.assertEqual(paged['meta']['pages'], paged['meta']['total'])  # one item per page
        self.assertEqual(paged['meta']['page'], 1)
        beyond = self._api('GET', '/properties?limit=1&page=50').json()
        self.assertEqual(beyond['data'], [])
        self.assertEqual(beyond['meta']['total'], paged['meta']['total'])

    def test_detail_and_hidden_detail(self):
        detail = self._api('GET', f'/properties/{self.prop_own.id}').json()['data']
        self.assertEqual(detail['name'], 'API Own Flat')
        self.assertIn('photos', detail)
        self.assertIn('amenities', detail)
        self.assertTrue(detail['web_url'].endswith(f'/properties/{self.prop_own.id}')
                        or '/properties/' in detail['web_url'])
        hidden = self._api('GET', f'/properties/{self.prop_hidden.id}')
        self.assertEqual(hidden.status_code, 404)

    def test_home_payload_shape(self):
        data = self._api('GET', '/home').json()
        for key in ('welcome', 'counts', 'featured', 'latest', 'areas', 'types'):
            self.assertIn(key, data)
        self.assertIn('Welcome to', data['welcome']['title'])

    # ---------- enquiries ----------
    def test_inquiry_validation(self):
        response = self._api('POST', '/inquiries', {'property_id': self.prop_own.id, 'name': '', 'email': 'bad'})
        self.assertEqual(response.status_code, 422)
        details = response.json()['error']['details']
        self.assertIn('name', details)
        self.assertIn('email', details)

    def test_rent_inquiry_from_app_returns_draft_reference(self):
        response = self._api('POST', '/inquiries', {
            'property_id': self.prop_sale.id, 'name': 'Lease Applicant', 'email': 'lease.applicant@example.com',
            'intent': 'buy'})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertTrue(response.json()['data']['reference'].startswith('SAL/'))

    def test_inquiry_created_from_app(self):
        response = self._api('POST', '/inquiries', {
            'property_id': self.prop_sale.id, 'name': 'App Visitor', 'email': 'app.visitor@example.com',
            'intent': 'buy', 'preferred_date': '2026-12-05', 'message': 'Is it available?'})
        self.assertEqual(response.status_code, 201, response.text)
        inquiry = self.env['property.inquiry'].sudo().search([('email', '=', 'app.visitor@example.com')])
        self.assertEqual(inquiry.source, 'app')
        self.assertEqual(inquiry.intent, 'buy')

    def test_listing_request_created(self):
        response = self._api('POST', '/listing-requests', {
            'name': 'Owner App', 'email': 'owner.app@example.com', 'purpose': 'sale', 'expected_price': 500000})
        self.assertEqual(response.status_code, 201)
        self.assertTrue(self.env['property.listing.request'].sudo().search(
            [('email', '=', 'owner.app@example.com')]))

    # ---------- tenant ----------
    def test_tenant_sees_only_own_leases(self):
        tokens = self._login()
        leases = self._api('GET', '/me/leases', token=tokens['access_token']).json()['data']
        self.assertEqual([l['id'] for l in leases], [self.lease_own.id])
        detail = self._api('GET', f'/me/leases/{self.lease_own.id}', token=tokens['access_token']).json()['data']
        self.assertEqual(len(detail['schedule']), len(self.lease_own.schedule_ids))
        blocked = self._api('GET', f'/me/leases/{self.lease_other.id}', token=tokens['access_token'])
        self.assertEqual(blocked.status_code, 404)

    def test_maintenance_request_from_app(self):
        tokens = self._login()
        response = self._api('POST', '/me/maintenance', {
            'lease_id': self.lease_own.id, 'subject': 'AC not cooling', 'priority': '3'},
            token=tokens['access_token'])
        self.assertEqual(response.status_code, 201, response.text)
        self.assertTrue(response.json()['data']['reference'].startswith('MNT/'))
        listed = self._api('GET', '/me/maintenance', token=tokens['access_token']).json()['data']
        self.assertEqual(listed[0]['subject'], 'AC not cooling')
        other = self._api('POST', '/me/maintenance', {
            'lease_id': self.lease_other.id, 'subject': 'Not mine'}, token=tokens['access_token'])
        self.assertEqual(other.status_code, 404)

    def test_favourites_add_list_remove(self):
        tokens = self._login()
        token = tokens['access_token']
        self.assertEqual(self._api('PUT', f'/me/favorites/{self.prop_sale.id}', {}, token=token).status_code, 201)
        self.assertEqual(self._api('PUT', f'/me/favorites/{self.prop_sale.id}', {}, token=token).status_code, 200)
        favs = self._api('GET', '/me/favorites', token=token).json()['data']
        self.assertEqual([p['id'] for p in favs], [self.prop_sale.id])
        self.assertEqual(self._api('PUT', f'/me/favorites/{self.prop_hidden.id}', {}, token=token).status_code, 404)
        self.assertEqual(self._api('DELETE', f'/me/favorites/{self.prop_sale.id}', token=token).status_code, 200)
        self.assertEqual(self._api('GET', '/me/favorites', token=token).json()['data'], [])


@tagged('post_install', '-at_install')
class TestPortalUserWebsite(HttpCase):
    """A logged-in tenant (portal user) must see the public website like any visitor."""

    def setUp(self):
        super().setUp()
        self.tenant = self.env['res.users'].create({
            'name': 'Website Tenant', 'login': 'website_tenant_rs@example.com', 'password': PASSWORD,
            'group_ids': [(6, 0, [self.env.ref('base.group_portal').id])]})
        self.env['property.property'].create({
            'name': 'Portal Visible Flat', 'usage': 'rent', 'rent_price': 1100, 'is_published': True})

    def test_portal_user_sees_home_and_listing(self):
        self.authenticate(self.tenant.login, PASSWORD)
        home = self.url_open('/property-home')
        self.assertEqual(home.status_code, 200)
        self.assertIn('Welcome back', home.text)
        listing = self.url_open('/properties')
        self.assertEqual(listing.status_code, 200)
        self.assertIn('Portal Visible Flat', listing.text)
