# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models


class PropertyInquiry(models.Model):
    _name = 'property.inquiry'
    _description = 'Property Enquiry'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char('Contact Name', required=True, tracking=True)
    email = fields.Char('Email', tracking=True)
    phone = fields.Char('Phone')
    message = fields.Text('Message')
    property_id = fields.Many2one('property.property', string='Property', required=True,
                                  ondelete='cascade', index=True)
    partner_id = fields.Many2one('res.partner', string='Contact', index=True)
    intent = fields.Selection(
        [('rent', 'Rent'), ('buy', 'Buy'), ('info', 'More Information')],
        string='Interested In', default='info', required=True, tracking=True)
    preferred_date = fields.Date('Preferred Viewing Date')
    source = fields.Selection([('website', 'Website'), ('app', 'Mobile App'), ('manual', 'Manual')], default='manual')
    state = fields.Selection(
        [('new', 'New'), ('contacted', 'Contacted'), ('viewing', 'Viewing Scheduled'),
         ('closed', 'Closed')],
        default='new', required=True, tracking=True, index=True)
    company_id = fields.Many2one(related='property_id.company_id', store=True, readonly=True)
    contract_id = fields.Many2one('property.contract', string='Draft Lease', copy=False, readonly=True)
    sale_id = fields.Many2one('property.sale', string='Draft Sale', copy=False, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('partner_id') and vals.get('email'):
                partner = self.env['res.partner'].sudo().search(
                    [('email', '=ilike', vals['email'])], limit=1)
                if partner:
                    vals['partner_id'] = partner.id
        inquiries = super().create(vals_list)
        for inquiry in inquiries:
            if inquiry.source in ('website', 'app') and inquiry.intent in ('rent', 'buy'):
                inquiry._create_transaction()
        return inquiries

    def _get_or_create_partner(self):
        self.ensure_one()
        if self.partner_id:
            return self.partner_id
        Partner = self.env['res.partner'].sudo()
        partner = Partner.search([('email', '=ilike', self.email)], limit=1) if self.email else Partner
        if not partner:
            partner = Partner.create({'name': self.name, 'email': self.email, 'phone': self.phone or False})
        self.partner_id = partner
        return partner

    def _create_transaction(self):
        """Turn a website/app rent or buy request into a DRAFT lease or sale on the property.

        The property status only changes when staff confirm the draft (start the lease,
        reserve the sale), so a visitor cannot take a property off the market by clicking.
        """
        self.ensure_one()
        prop = self.property_id.sudo()
        partner = self._get_or_create_partner()
        today = fields.Date.context_today(self)
        if self.intent == 'rent':
            if prop.usage not in ('rent', 'both') or not prop.rent_price:
                return
            start = max(self.preferred_date or today, today)
            contract = self.env['property.contract'].sudo().create({
                'property_id': prop.id,
                'tenant_id': partner.id,
                'rent_amount': prop.rent_price,
                'start_date': start,
                'end_date': start + relativedelta(months=12) - timedelta(days=1),
                'notes': f'Created from a {self.source} rent request. {self.message or ""}'.strip(),
            })
            self.contract_id = contract
            summary, record = self.env._('Review draft lease %s', contract.name), contract
        elif self.intent == 'buy':
            if prop.usage not in ('sale', 'both') or not prop.sale_price:
                return
            sale = self.env['property.sale'].sudo().create({
                'property_id': prop.id,
                'buyer_id': partner.id,
                'sale_price': prop.sale_price,
                'date': today,
                'notes': f'Created from a {self.source} purchase request. {self.message or ""}'.strip(),
            })
            self.sale_id = sale
            summary, record = self.env._('Review draft sale %s', sale.name), sale
        else:
            return
        record.message_post(body=self.env._('Created automatically from a website request by %(name)s (%(email)s).',
                                           name=self.name, email=self.email))
        prop.message_post(body=self.env._('New %(kind)s request from %(name)s. Draft %(ref)s created.',
                                         kind=self.intent, name=self.name, ref=record.name))
        prop.activity_schedule('mail.mail_activity_data_todo', date_deadline=today, summary=summary,
                               user_id=(prop.manager_id or self.env.user).id)
        self.state = 'contacted' if self.state == 'new' else self.state

    def action_mark_contacted(self):
        self.write({'state': 'contacted'})

    def action_schedule_viewing(self):
        self.write({'state': 'viewing'})

    def action_close(self):
        self.write({'state': 'closed'})
