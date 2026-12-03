import re
# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged
from odoo.tests.common import TransactionCase


class TestPropertyRentSale(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Invoicing needs a sales journal; a fresh test DB has none without a chart of accounts.
        income = cls.env['account.account'].create({
            'name': 'Rent & Sale Income', 'code': '700100', 'account_type': 'income'})
        receivable = cls.env['account.account'].create({
            'name': 'Test Receivable', 'code': '121100', 'account_type': 'asset_receivable'})
        cls.env['account.journal'].create({
            'name': 'Test Sales', 'type': 'sale', 'code': 'TSAL',
            'company_id': cls.env.company.id,
        })
        # Invoice lines need an income account (from the product); the balancing line needs
        # a receivable account (from the customer).
        for xmlid in ('product_property_rent', 'product_property_sale'):
            cls.env.ref(f'property_rent_sale.{xmlid}').product_tmpl_id.property_account_income_id = income
        cls.owner = cls.env['res.partner'].create({'name': 'Test Landlord'})
        cls.tenant = cls.env['res.partner'].create({'name': 'Test Tenant', 'email': 't@example.com'})
        cls.buyer = cls.env['res.partner'].create({'name': 'Test Buyer'})
        cls.tenant.property_account_receivable_id = receivable
        cls.buyer.property_account_receivable_id = receivable
        cls.property = cls.env['property.property'].create({
            'name': 'Test Flat',
            'owner_id': cls.owner.id,
            'usage': 'both',
            'rent_price': 3000,
            'sale_price': 300000,
            'deposit_months': 2,
            'is_published': True,
        })

    def _contract(self, start, end, rent=3000, freq='monthly', prop=None):
        return self.env['property.contract'].create({
            'property_id': (prop or self.property).id,
            'tenant_id': self.tenant.id,
            'start_date': start,
            'end_date': end,
            'rent_amount': rent,
            'payment_frequency': freq,
        })

    # --- Lease schedule ---
    def test_monthly_schedule_full_year(self):
        contract = self._contract(date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(contract.name[:4], 'LSE/')
        contract.action_start()
        self.assertEqual(contract.state, 'running')
        self.assertEqual(len(contract.schedule_ids), 12)
        self.assertAlmostEqual(contract.total_rent, 36000.0)
        self.assertEqual(self.property.state, 'rented')
        self.assertEqual(self.property.current_tenant_id, self.tenant)

    def test_quarterly_schedule(self):
        contract = self._contract(date(2026, 1, 1), date(2026, 12, 31), freq='quarterly')
        contract.action_start()
        self.assertEqual(len(contract.schedule_ids), 4)
        self.assertAlmostEqual(contract.schedule_ids[0].amount, 9000.0)

    def test_last_period_is_prorated(self):
        # 15 Jan - 10 Mar: Jan 15-Feb 14 (full), Feb 15-Mar 10 (prorated, 24 of 28 days)
        contract = self._contract(date(2026, 1, 15), date(2026, 3, 10))
        contract.action_start()
        lines = contract.schedule_ids.sorted('sequence')
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0].period_end, date(2026, 2, 14))
        self.assertEqual(lines[-1].period_end, date(2026, 3, 10))
        self.assertLess(lines[-1].amount, 3000)

    def test_overlapping_running_lease_is_blocked(self):
        first = self._contract(date(2027, 1, 1), date(2027, 12, 31), prop=self.env['property.property'].create({
            'name': 'Overlap Test', 'usage': 'rent', 'rent_price': 1000}))
        first.action_start()
        clash = self._contract(date(2027, 6, 1), date(2028, 5, 31), prop=first.property_id)
        with self.assertRaises(UserError):
            clash.action_start()

    def test_terminate_releases_property_and_drops_future_schedule(self):
        today = fields.Date.context_today(self.env['property.contract'])
        prop = self.env['property.property'].create({'name': 'Terminate Test', 'usage': 'rent',
                                                     'rent_price': 1000})
        contract = self._contract(today - relativedelta(months=1), today + relativedelta(months=11),
                                  rent=1000, prop=prop)
        contract.action_start()
        self.assertEqual(prop.state, 'rented')
        contract.action_terminate()
        self.assertEqual(contract.state, 'terminated')
        self.assertEqual(prop.state, 'available')
        self.assertFalse(contract.schedule_ids.filtered(
            lambda l: not l.invoice_id and l.due_date > today))

    def test_renew_creates_next_period_draft(self):
        contract = self._contract(date(2026, 1, 1), date(2026, 12, 31))
        contract.action_start()
        action = contract.action_renew()
        renewal = self.env['property.contract'].browse(action['res_id'])
        self.assertEqual(renewal.state, 'draft')
        self.assertEqual(renewal.start_date, date(2027, 1, 1))
        self.assertEqual(renewal.end_date, date(2027, 12, 31))
        self.assertEqual(renewal.tenant_id, self.tenant)

    def test_cron_creates_invoices_only_for_due_lines(self):
        today = fields.Date.context_today(self.env['property.contract'])
        prop = self.env['property.property'].create({'name': 'Cron Test', 'usage': 'rent',
                                                     'rent_price': 500})
        contract = self._contract(today - relativedelta(months=2), today + relativedelta(months=6),
                                  rent=500, prop=prop)
        contract.action_start()
        self.env['property.rent.schedule']._cron_generate_rent_invoices()
        billed = contract.schedule_ids.filtered(lambda l: l.invoice_id)
        due = contract.schedule_ids.filtered(lambda l: l.due_date <= today)
        self.assertEqual(billed, due)
        self.assertTrue(billed)
        self.assertEqual(billed[0].invoice_id.move_type, 'out_invoice')
        self.assertEqual(billed[0].invoice_id.partner_id, self.tenant)
        self.assertEqual(billed[0].state, 'invoiced')
        # Running it again must not duplicate invoices
        count = self.env['account.move'].search_count([('invoice_origin', '=', contract.name)])
        self.env['property.rent.schedule']._cron_generate_rent_invoices()
        self.assertEqual(count, self.env['account.move'].search_count(
            [('invoice_origin', '=', contract.name)]))

    # --- Sales ---
    def test_sale_partial_payment_flow(self):
        sale = self.env['property.sale'].create({
            'property_id': self.property.id,
            'buyer_id': self.buyer.id,
            'sale_price': 300000,
            'deposit_amount': 60000,
            'commission_percent': 2,
        })
        self.assertEqual(sale.name[:4], 'SAL/')
        self.assertAlmostEqual(sale.commission_amount, 6000.0)
        sale.action_confirm()
        self.assertEqual(self.property.state, 'reserved')
        sale.action_create_invoices()
        self.assertEqual(sale.state, 'invoiced')
        self.assertAlmostEqual(sale.deposit_invoice_id.amount_total, 60000.0)
        self.assertAlmostEqual(sale.balance_invoice_id.amount_total, 240000.0)
        with self.assertRaises(UserError):
            sale.action_mark_sold()  # nothing paid yet

    def test_sale_cancel_releases_reservation(self):
        prop = self.env['property.property'].create({'name': 'Cancel Sale', 'usage': 'sale',
                                                     'sale_price': 1000})
        sale = self.env['property.sale'].create({'property_id': prop.id, 'buyer_id': self.buyer.id,
                                                 'sale_price': 1000})
        sale.action_confirm()
        self.assertEqual(prop.state, 'reserved')
        sale.action_cancel()
        self.assertEqual(prop.state, 'available')

    def test_cannot_sell_rented_property(self):
        prop = self.env['property.property'].create({'name': 'Busy', 'usage': 'both',
                                                     'sale_price': 1000, 'rent_price': 100})
        contract = self.env['property.contract'].create({
            'property_id': prop.id, 'tenant_id': self.tenant.id, 'rent_amount': 100,
            'start_date': date(2026, 1, 1), 'end_date': date(2026, 12, 31)})
        contract.action_start()
        self.assertEqual(prop.state, 'rented')
        with self.assertRaises(UserError):
            prop._check_not_occupied()

    # --- Maintenance ---
    def test_maintenance_lifecycle(self):
        request = self.env['property.maintenance'].create({
            'name': 'Leaking tap', 'property_id': self.property.id, 'priority': '2'})
        self.assertEqual(request.ref[:4], 'MNT/')
        request.action_start()
        self.assertEqual(request.state, 'in_progress')
        request.action_done()
        self.assertEqual(request.state, 'done')
        self.assertTrue(request.date_done)
        with self.assertRaises(UserError):
            request.action_cancel()


@tagged('post_install', '-at_install')
class TestPropertyWebsite(HttpCase):

    def setUp(self):
        super().setUp()
        self.published = self.env['property.property'].create({
            'name': 'Visible Villa', 'usage': 'rent', 'rent_price': 9000, 'city': 'Riyadh',
            'is_published': True})
        self.hidden = self.env['property.property'].create({
            'name': 'Secret Penthouse', 'usage': 'rent', 'rent_price': 99000, 'is_published': False})

    def test_listing_shows_only_published(self):
        response = self.url_open('/properties')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Visible Villa', response.text)
        self.assertNotIn('Secret Penthouse', response.text)

    def test_detail_page_and_hidden_property_404(self):
        self.assertEqual(self.url_open(f'/properties/{self.published.id}').status_code, 200)
        self.assertEqual(self.url_open(f'/properties/{self.hidden.id}').status_code, 404)

    def test_enquiry_creates_lead(self):
        before = self.env['property.inquiry'].sudo().search_count([])
        page = self.url_open(f'/properties/{self.published.id}').text
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        self.url_open(f'/properties/{self.published.id}/inquiry', data={
            'csrf_token': token, 'name': 'Web Visitor', 'email': 'visitor@example.com',
            'message': 'Viewing?'})
        after = self.env['property.inquiry'].sudo().search_count([])
        self.assertEqual(after, before + 1)

    def test_portal_leases_require_login(self):
        response = self.url_open('/my/leases', allow_redirects=False)
        self.assertIn(response.status_code, (302, 303))


@tagged('post_install', '-at_install')
class TestPropertyTenantPortal(HttpCase):

    def setUp(self):
        super().setUp()
        today = fields.Date.context_today(self.env['property.contract'])
        self.password = 'tenant-pass-123'
        self.tenant_user = self.env['res.users'].create({
            'name': 'Portal Tenant',
            'login': 'portal_tenant_rs@example.com',
            'password': self.password,
            'group_ids': [(6, 0, [self.env.ref('base.group_portal').id])],
        })
        other_partner = self.env['res.partner'].create({'name': 'Someone Else'})
        prop_a = self.env['property.property'].create({'name': 'Portal Flat A', 'usage': 'rent',
                                                       'rent_price': 1200, 'is_published': True})
        prop_b = self.env['property.property'].create({'name': 'Portal Flat B', 'usage': 'rent',
                                                       'rent_price': 1500})
        self.own_contract = self.env['property.contract'].create({
            'property_id': prop_a.id, 'tenant_id': self.tenant_user.partner_id.id,
            'rent_amount': 1200, 'start_date': today - relativedelta(months=1),
            'end_date': today + relativedelta(months=11)})
        self.own_contract.action_start()
        self.other_contract = self.env['property.contract'].create({
            'property_id': prop_b.id, 'tenant_id': other_partner.id,
            'rent_amount': 1500, 'start_date': today - relativedelta(months=1),
            'end_date': today + relativedelta(months=11)})
        self.other_contract.action_start()

    def test_tenant_sees_only_own_lease(self):
        self.authenticate(self.tenant_user.login, self.password)
        listing = self.url_open('/my/leases')
        self.assertEqual(listing.status_code, 200)
        self.assertIn(self.own_contract.name, listing.text)
        self.assertNotIn(self.other_contract.name, listing.text)
        detail = self.url_open(f'/my/leases/{self.own_contract.id}')
        self.assertEqual(detail.status_code, 200)
        self.assertIn('Portal Flat A', detail.text)
        # Another tenant's lease must not be reachable
        blocked = self.url_open(f'/my/leases/{self.other_contract.id}', allow_redirects=False)
        self.assertIn(blocked.status_code, (302, 303))

    def test_tenant_raises_maintenance_request(self):
        self.authenticate(self.tenant_user.login, self.password)
        form = self.url_open(f'/my/leases/{self.own_contract.id}/maintenance/new')
        self.assertEqual(form.status_code, 200)
        token = re.search(r'name="csrf_token" value="([^"]+)"', form.text).group(1)
        before = self.env['property.maintenance'].sudo().search_count([])
        self.url_open(f'/my/leases/{self.own_contract.id}/maintenance/new', data={
            'csrf_token': token, 'name': 'Air conditioner not cooling',
            'priority': '3', 'description': 'Since Monday'})
        after_request = self.env['property.maintenance'].sudo().search(
            [('name', '=', 'Air conditioner not cooling')])
        self.assertEqual(self.env['property.maintenance'].sudo().search_count([]), before + 1)
        self.assertEqual(after_request.contract_id, self.own_contract)
        self.assertEqual(after_request.partner_id, self.tenant_user.partner_id)
        self.assertEqual(after_request.priority, '3')

    def test_contract_report_renders(self):
        html = self.env['ir.actions.report']._render_qweb_html(
            'property_rent_sale.report_property_contract', self.own_contract.ids)[0]
        self.assertIn(b'Lease Agreement', html)
        self.assertIn(b'Portal Flat A', html)


class TestPropertyViews(TransactionCase):

    def test_kanban_declares_every_field_it_uses(self):
        """Odoo only loads fields declared in a view; using an undeclared one breaks the client."""
        import re
        arch = self.env['property.property'].get_views([(False, 'kanban')])['views']['kanban']['arch']
        declared = set(re.findall(r'<field name="([^"]+)"', arch))
        used = set(re.findall(r'record\.([a-z_0-9]+)', arch))
        self.assertFalse(used - declared, f'kanban uses undeclared fields: {used - declared}')


@tagged('post_install', '-at_install')
class TestPropertyWebsiteExperience(HttpCase):

    def setUp(self):
        super().setUp()
        Property = self.env['property.property']
        self.rent_only = Property.create({
            'name': 'UX Rent Flat', 'usage': 'rent', 'rent_price': 2500, 'is_published': True})
        self.sale_only = Property.create({
            'name': 'UX Sale Villa', 'usage': 'sale', 'sale_price': 900000, 'is_published': True})

    def test_rent_tab_filters_out_sale_only(self):
        page = self.url_open('/properties?usage=rent').text
        self.assertIn('UX Rent Flat', page)
        self.assertNotIn('UX Sale Villa', page)

    def test_sale_tab_filters_out_rent_only(self):
        page = self.url_open('/properties?usage=sale').text
        self.assertIn('UX Sale Villa', page)
        self.assertNotIn('UX Rent Flat', page)

    def test_detail_offers_only_the_actions_that_apply(self):
        rent_page = self.url_open(f'/properties/{self.rent_only.id}').text
        self.assertIn('intent=rent', rent_page)
        self.assertNotIn('intent=buy', rent_page)
        sale_page = self.url_open(f'/properties/{self.sale_only.id}').text
        self.assertIn('intent=buy', sale_page)
        self.assertNotIn('intent=rent', sale_page)

    def test_request_stores_intent_and_viewing_date(self):
        page = self.url_open(f'/properties/{self.rent_only.id}').text
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        self.url_open(f'/properties/{self.rent_only.id}/inquiry', data={
            'csrf_token': token, 'name': 'Intent Tester', 'email': 'intent@example.com',
            'intent': 'rent', 'preferred_date': '2026-12-01', 'message': 'Weekend viewing'})
        inquiry = self.env['property.inquiry'].sudo().search([('email', '=', 'intent@example.com')])
        self.assertEqual(inquiry.intent, 'rent')
        self.assertEqual(str(inquiry.preferred_date), '2026-12-01')
        self.assertEqual(inquiry.source, 'website')

    def test_unknown_intent_falls_back_to_info(self):
        page = self.url_open(f'/properties/{self.rent_only.id}').text
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        self.url_open(f'/properties/{self.rent_only.id}/inquiry', data={
            'csrf_token': token, 'name': 'Fallback', 'email': 'fallback@example.com',
            'intent': 'hack', 'preferred_date': 'not-a-date'})
        inquiry = self.env['property.inquiry'].sudo().search([('email', '=', 'fallback@example.com')])
        self.assertEqual(inquiry.intent, 'info')
        self.assertFalse(inquiry.preferred_date)


@tagged('post_install', '-at_install')
class TestPropertyHomepage(HttpCase):

    def setUp(self):
        super().setUp()
        self.env['website'].search([]).write({'homepage_url': '/property-home'})
        self.env['property.property'].create({
            'name': 'Home Page Flat', 'usage': 'rent', 'rent_price': 1800, 'is_published': True})

    def test_root_serves_home_page(self):
        response = self.url_open('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Exceptional Properties', response.text)
        self.assertIn('Featured properties', response.text)
        self.assertIn('Home Page Flat', response.text)


@tagged('post_install', '-at_install')
class TestPropertySearchPower(HttpCase):

    def setUp(self):
        super().setUp()
        Property = self.env['property.property']
        self.pool = self.env['property.amenity'].create({'name': 'Test Pool'})
        self.gym = self.env['property.amenity'].create({'name': 'Test Gym'})
        self.both = Property.create({
            'name': 'Search Both Amenities', 'usage': 'rent', 'rent_price': 3000,
            'district': 'Test District North', 'furnished': 'furnished', 'parking': 2,
            'is_published': True, 'amenity_ids': [(6, 0, [self.pool.id, self.gym.id])]})
        self.one = Property.create({
            'name': 'Search One Amenity', 'usage': 'rent', 'rent_price': 3100,
            'district': 'Test District South', 'furnished': 'unfurnished', 'parking': 0,
            'is_published': True, 'amenity_ids': [(6, 0, [self.pool.id])]})

    def test_district_filter(self):
        page = self.url_open('/properties?district=Test%20District%20North').text
        self.assertIn('Search Both Amenities', page)
        self.assertNotIn('Search One Amenity', page)

    def test_furnished_and_parking_filters(self):
        page = self.url_open('/properties?furnished=furnished&parking=1').text
        self.assertIn('Search Both Amenities', page)
        self.assertNotIn('Search One Amenity', page)

    def test_amenities_must_all_match(self):
        pool_only = self.url_open(f'/properties?amenity={self.pool.id}').text
        self.assertIn('Search One Amenity', pool_only)
        both = self.url_open(f'/properties?amenity={self.pool.id}&amenity={self.gym.id}').text
        self.assertIn('Search Both Amenities', both)
        self.assertNotIn('Search One Amenity', both)

    def test_list_view_and_map_render(self):
        self.both.write({'latitude': 24.7, 'longitude': 46.6})
        response = self.url_open('/properties?view=list')
        self.assertEqual(response.status_code, 200)
        self.assertIn('prs-card-row', response.text)
        self.assertIn('openstreetmap', response.text)


@tagged('post_install', '-at_install')
class TestPropertyDetailAndRequests(HttpCase):

    def setUp(self):
        super().setUp()
        self.agent = self.env['res.users'].create({
            'name': 'Agent Test Person', 'login': 'agent_test_rs@example.com',
            'email': 'agent_test_rs@example.com', 'phone': '+966 50 000 0000'})
        self.prop = self.env['property.property'].create({
            'name': 'Gallery Villa', 'usage': 'both', 'rent_price': 12000, 'sale_price': 2000000,
            'area': 400, 'district': 'Test Gallery Area', 'agent_id': self.agent.id,
            'is_published': True})
        self.env['property.image'].create([
            {'property_id': self.prop.id, 'name': 'Photo two',
             'image': 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='},
        ])

    def test_detail_shows_gallery_agent_and_calculator(self):
        page = self.url_open(f'/properties/{self.prop.id}').text
        self.assertIn('prs-thumbs', page)
        self.assertIn('Agent Test Person', page)
        self.assertIn('Mortgage calculator', page)
        self.assertIn('Test Gallery Area', page)

    def test_agent_details_visible_without_login(self):
        page = self.url_open(f'/properties/{self.prop.id}').text
        self.assertIn('+966 50 000 0000', page)

    def test_list_your_property_creates_request(self):
        page = self.url_open('/list-your-property').text
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        self.url_open('/list-your-property/submit', data={
            'csrf_token': token, 'name': 'Owner Request', 'email': 'owner.request@example.com',
            'purpose': 'sale', 'district': 'Al Test', 'expected_price': '750000', 'area': '150'})
        request = self.env['property.listing.request'].sudo().search(
            [('email', '=', 'owner.request@example.com')])
        self.assertEqual(request.purpose, 'sale')
        self.assertEqual(request.state, 'new')
        self.assertEqual(request.expected_price, 750000)

    def test_home_lists_featured_and_areas(self):
        self.prop.is_featured = True
        page = self.url_open('/property-home').text
        self.assertIn('Gallery Villa', page)
        self.assertIn('Popular areas', page)
        self.assertIn('Meet our agents', page)
