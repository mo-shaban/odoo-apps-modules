# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestRequestsCreateRecords(TransactionCase):

    def setUp(self):
        super().setUp()
        self.rent_prop = self.env['property.property'].create({
            'name': 'Request Rent Flat', 'usage': 'rent', 'rent_price': 3500, 'deposit_months': 2,
            'is_published': True})
        self.sale_prop = self.env['property.property'].create({
            'name': 'Request Sale Villa', 'usage': 'sale', 'sale_price': 900000, 'is_published': True})
        self.both_prop = self.env['property.property'].create({
            'name': 'Request Both', 'usage': 'both', 'rent_price': 5000, 'sale_price': 700000,
            'is_published': True})

    def _request(self, prop, intent, source='website', **extra):
        vals = {'name': 'Visitor One', 'email': 'visitor.one@example.com', 'phone': '+966500000001',
                'property_id': prop.id, 'intent': intent, 'source': source}
        vals.update(extra)
        return self.env['property.inquiry'].sudo().create(vals)

    def test_website_rent_request_creates_draft_lease(self):
        inquiry = self._request(self.rent_prop, 'rent', preferred_date='2027-03-01')
        contract = inquiry.contract_id
        self.assertTrue(contract)
        self.assertEqual(contract.state, 'draft')
        self.assertEqual(contract.property_id, self.rent_prop)
        self.assertEqual(contract.rent_amount, 3500)
        self.assertEqual(str(contract.start_date), '2027-03-01')
        self.assertEqual(contract.tenant_id.email, 'visitor.one@example.com')
        self.assertEqual(inquiry.partner_id, contract.tenant_id)

    def test_rent_request_does_not_take_property_off_market(self):
        self._request(self.rent_prop, 'rent')
        self.assertEqual(self.rent_prop.state, 'available')
        self.assertFalse(self.rent_prop.current_contract_id)

    def test_website_buy_request_creates_draft_sale(self):
        inquiry = self._request(self.sale_prop, 'buy')
        sale = inquiry.sale_id
        self.assertTrue(sale)
        self.assertEqual(sale.state, 'draft')
        self.assertEqual(sale.sale_price, 900000)
        self.assertEqual(sale.buyer_id.email, 'visitor.one@example.com')
        self.assertEqual(self.sale_prop.state, 'available')

    def test_both_usage_creates_the_matching_draft(self):
        rent = self._request(self.both_prop, 'rent')
        buy = self._request(self.both_prop, 'buy', email='visitor.two@example.com')
        self.assertTrue(rent.contract_id)
        self.assertTrue(buy.sale_id)

    def test_request_for_unavailable_purpose_creates_nothing(self):
        inquiry = self._request(self.sale_prop, 'rent')
        self.assertFalse(inquiry.contract_id)
        inquiry2 = self._request(self.rent_prop, 'buy', email='visitor.three@example.com')
        self.assertFalse(inquiry2.sale_id)

    def test_info_and_staff_entries_create_nothing(self):
        self.assertFalse(self._request(self.rent_prop, 'info').contract_id)
        manual = self._request(self.rent_prop, 'rent', source='manual', email='staff.entry@example.com')
        self.assertFalse(manual.contract_id)

    def test_property_shows_the_requests_and_draft_records(self):
        self._request(self.rent_prop, 'rent')
        self.rent_prop.invalidate_recordset()
        self.assertEqual(self.rent_prop.inquiry_count, 1)
        self.assertEqual(self.rent_prop.contract_count, 1)
        self.assertTrue(self.rent_prop.message_ids)
        self.assertTrue(self.rent_prop.activity_ids)

    def test_staff_confirms_draft_then_property_updates(self):
        inquiry = self._request(self.rent_prop, 'rent')
        inquiry.contract_id.action_start()
        self.assertEqual(self.rent_prop.state, 'rented')
        self.assertEqual(self.rent_prop.current_tenant_id, inquiry.contract_id.tenant_id)
