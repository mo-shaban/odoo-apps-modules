# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from odoo.tests.common import JsonRpcException
from odoo.tests import HttpCase, tagged

PASSWORD = 'dash-pass-123'


@tagged('post_install', '-at_install')
class TestDashboard(HttpCase):

    def setUp(self):
        super().setUp()
        self.staff = self.env['res.users'].create({
            'name': 'Dashboard Staff', 'login': 'dash_staff_rs@example.com', 'password': PASSWORD,
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id,
                                  self.env.ref('property_rent_sale.group_property_user').id])]})
        self.portal = self.env['res.users'].create({
            'name': 'Dashboard Tenant', 'login': 'dash_tenant_rs@example.com', 'password': PASSWORD,
            'group_ids': [(6, 0, [self.env.ref('base.group_portal').id])]})
        rented = self.env['property.property'].create({
            'name': 'Dash Rented', 'usage': 'rent', 'rent_price': 2000, 'is_published': True})
        self.env['property.property'].create({
            'name': 'Dash Vacant', 'usage': 'rent', 'rent_price': 1500, 'is_published': True})
        self.env['property.property'].create({
            'name': 'Dash For Sale', 'usage': 'sale', 'sale_price': 500000, 'is_published': True})
        tenant = self.env['res.partner'].create({'name': 'Dash Tenant Partner'})
        from dateutil.relativedelta import relativedelta
        from odoo import fields
        today = fields.Date.context_today(self.env['property.contract'])
        contract = self.env['property.contract'].create({
            'property_id': rented.id, 'tenant_id': tenant.id, 'rent_amount': 2000,
            'start_date': today - relativedelta(months=1), 'end_date': today + relativedelta(months=11)})
        contract.action_start()

    def _call(self, login):
        self.authenticate(login, PASSWORD)
        return self.make_jsonrpc_request('/property/dashboard/data', {})

    def test_staff_sees_real_figures(self):
        data = self._call(self.staff.login)
        kpis = data['kpis']
        # two rentable units (rent usage), one of them rented
        self.assertEqual(kpis['rentable'], 2)
        self.assertEqual(kpis['occupied'], 1)
        self.assertEqual(kpis['occupancy'], 50)
        self.assertEqual(kpis['rent_roll'], 2000)
        self.assertEqual(kpis['tenants'], 1)
        self.assertEqual(data['total_properties'], 3)
        self.assertEqual(len(data['revenue']['months']), 12)
        self.assertEqual(len(data['revenue']['due']), 12)
        self.assertGreater(sum(data['revenue']['due']), 0)
        self.assertEqual(data['occupancy'], {'occupied': 1, 'vacant': 1, 'other': 0})
        names = [p['name'] for p in data['properties']]
        self.assertIn('Dash Rented', names)
        self.assertIn('Dash For Sale', names)

    def test_tenant_cannot_open_the_dashboard(self):
        self.authenticate(self.portal.login, PASSWORD)
        with self.assertRaises(JsonRpcException):
            self.make_jsonrpc_request('/property/dashboard/data', {})
