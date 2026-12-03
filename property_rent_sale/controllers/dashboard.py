# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from dateutil.relativedelta import relativedelta

from odoo import fields, http
from odoo.exceptions import AccessError
from odoo.http import request
from odoo.tools import html2plaintext

ACTIVITY_MODELS = ['property.property', 'property.contract', 'property.sale',
                   'property.maintenance', 'property.inquiry', 'property.listing.request']
PAID_STATES = ('paid', 'in_payment')


class PropertyDashboard(http.Controller):

    @http.route('/property/dashboard/data', type='jsonrpc', auth='user')
    def dashboard_data(self):
        env = request.env
        if not env.user.has_group('property_rent_sale.group_property_user'):
            raise AccessError(env._('You need access to Property Rent & Sale to open this dashboard.'))

        today = fields.Date.context_today(env['property.property'])
        Property = env['property.property']
        props = Property.search([('active', '=', True)])
        rentable = props.filtered(lambda p: p.usage in ('rent', 'both'))
        rentable_total = len(rentable)
        occupied = len(rentable.filtered(lambda p: p.state == 'rented'))
        vacant = len(rentable.filtered(lambda p: p.state == 'available'))

        running = env['property.contract'].search([('state', '=', 'running')])
        schedule = env['property.rent.schedule'].sudo()

        # Outstanding rent: posted rent invoices that are not paid yet.
        unpaid = schedule.search([('invoice_id.state', '=', 'posted'),
                                  ('invoice_id.payment_state', 'not in', PAID_STATES + ('reversed',))])
        outstanding = sum(inv.amount_residual for inv in unpaid.mapped('invoice_id'))

        # Revenue: rent due per month over the last 12 months, and how much was collected.
        first_month = today.replace(day=1) - relativedelta(months=11)
        keys = [(first_month + relativedelta(months=i)).strftime('%Y-%m') for i in range(12)]
        due = dict.fromkeys(keys, 0.0)
        collected = dict.fromkeys(keys, 0.0)
        for line in schedule.search([('due_date', '>=', first_month),
                                     ('due_date', '<=', today + relativedelta(months=1))]):
            key = line.due_date.strftime('%Y-%m')
            if key in due:
                due[key] += line.amount
                if line.invoice_id.payment_state in PAID_STATES:
                    collected[key] += line.amount

        properties = []
        for prop in Property.search([('active', '=', True)], order='listed_date desc, id desc', limit=6):
            properties.append({
                'id': prop.id,
                'name': prop.name,
                'district': prop.district or prop.city or '',
                'state': prop.state,
                'usage': prop.usage,
                'tenant': prop.current_tenant_id.name or '',
                'rent': prop.rent_price if prop.usage in ('rent', 'both') else 0,
                'sale': prop.sale_price if prop.usage in ('sale', 'both') else 0,
            })

        activity = []
        messages = env['mail.message'].search([
            ('model', 'in', ACTIVITY_MODELS),
            ('message_type', 'in', ('comment', 'notification')),
            ('body', '!=', False),
        ], order='date desc, id desc', limit=12)
        for msg in messages:
            text = html2plaintext(msg.body or '').strip()
            if not text:
                continue
            activity.append({
                'id': msg.id,
                'model': msg.model,
                'res_id': msg.res_id,
                'record': msg.record_name or '',
                'text': text[:160],
                'date': fields.Datetime.to_string(msg.date),
                'author': msg.author_id.name or '',
            })
            if len(activity) == 8:
                break

        company = env.company
        return {
            'currency': company.currency_id.name,
            'locale': (env.lang or 'en_US').split('_')[0],
            'total_properties': len(props),
            'kpis': {
                'occupancy': round(occupied * 100 / rentable_total) if rentable_total else None,
                'occupied': occupied,
                'rentable': rentable_total,
                'rent_roll': sum(running.mapped('rent_amount')),
                'tenants': len(running.mapped('tenant_id')),
                'outstanding': outstanding,
                'maintenance_open': env['property.maintenance'].search_count(
                    [('state', 'in', ('new', 'in_progress'))]),
            },
            'revenue': {
                'months': keys,
                'due': [round(due[k], 2) for k in keys],
                'collected': [round(collected[k], 2) for k in keys],
            },
            'occupancy': {
                'occupied': occupied,
                'vacant': vacant,
                'other': rentable_total - occupied - vacant,
            },
            'properties': properties,
            'activity': activity,
        }
