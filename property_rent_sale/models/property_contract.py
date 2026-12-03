# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from datetime import timedelta

from dateutil.relativedelta import relativedelta

import logging

from odoo import Command, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date

PERIOD_MONTHS = {'monthly': 1, 'quarterly': 3, 'yearly': 12}
_logger = logging.getLogger(__name__)


class PropertyContract(models.Model):
    _name = 'property.contract'
    _description = 'Lease Contract'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'portal.mixin']
    _order = 'start_date desc, id desc'

    # === SQL CONSTRAINTS ===
    _end_after_start = models.Constraint(
        'CHECK(end_date > start_date)', 'The lease end date must be after its start date.')
    _rent_positive = models.Constraint(
        'CHECK(rent_amount >= 0)', 'The rent amount cannot be negative.')

    # === FIELDS ===
    name = fields.Char('Contract Reference', default='New', readonly=True, copy=False, index=True)
    property_id = fields.Many2one('property.property', string='Property', required=True,
                                  tracking=True, index=True,
                                  domain="[('usage', 'in', ('rent', 'both'))]")
    tenant_id = fields.Many2one('res.partner', string='Tenant', required=True, tracking=True,
                                index=True)
    landlord_id = fields.Many2one(related='property_id.owner_id', string='Landlord',
                                  store=True, readonly=True)
    manager_id = fields.Many2one(related='property_id.manager_id', string='Property Manager',
                                 readonly=True)
    start_date = fields.Date('Start Date', required=True, tracking=True,
                             default=lambda self: fields.Date.context_today(self))
    end_date = fields.Date('End Date', required=True, tracking=True,
                           default=lambda self: fields.Date.context_today(self) + relativedelta(months=12) - timedelta(days=1))
    termination_date = fields.Date('Terminated On', copy=False, readonly=True)
    rent_amount = fields.Monetary('Rent per Month', currency_field='currency_id',
                                  required=True, tracking=True)
    payment_frequency = fields.Selection(
        [('monthly', 'Monthly'), ('quarterly', 'Quarterly'), ('yearly', 'Yearly')],
        string='Billing Frequency', default='monthly', required=True, tracking=True)
    period_months = fields.Integer(compute='_compute_period_months')
    deposit_amount = fields.Monetary('Security Deposit', currency_field='currency_id',
                                     compute='_compute_deposit_amount', store=True,
                                     readonly=False)
    currency_id = fields.Many2one(related='company_id.currency_id', store=True, readonly=True)
    company_id = fields.Many2one('res.company', required=True,
                                 default=lambda self: self.env.company)
    state = fields.Selection(
        [('draft', 'Draft'), ('running', 'Running'), ('expired', 'Expired'),
         ('terminated', 'Terminated')],
        default='draft', required=True, tracking=True, copy=False, index=True)
    schedule_ids = fields.One2many('property.rent.schedule', 'contract_id',
                                   string='Rent Schedule')
    total_rent = fields.Monetary('Total Contract Value', currency_field='currency_id',
                                 compute='_compute_total_rent')
    invoice_count = fields.Integer(compute='_compute_invoice_count')
    commission_user_id = fields.Many2one('res.users', string='Broker / Salesperson',
                                         tracking=True)
    commission_percent = fields.Float('Commission (%)', tracking=True)
    commission_amount = fields.Monetary('Commission Amount', currency_field='currency_id',
                                        compute='_compute_commission_amount', store=True)
    notes = fields.Text('Terms & Notes')

    # === COMPUTE METHODS ===
    @api.depends('payment_frequency')
    def _compute_period_months(self):
        for contract in self:
            contract.period_months = PERIOD_MONTHS.get(contract.payment_frequency, 1)

    @api.depends('property_id.deposit_months', 'rent_amount')
    def _compute_deposit_amount(self):
        for contract in self:
            months = contract.property_id.deposit_months or 0
            contract.deposit_amount = contract.rent_amount * months

    @api.depends('schedule_ids.amount')
    def _compute_total_rent(self):
        for contract in self:
            contract.total_rent = sum(contract.schedule_ids.mapped('amount'))

    @api.depends('total_rent', 'commission_percent')
    def _compute_commission_amount(self):
        for contract in self:
            contract.commission_amount = contract.total_rent * (contract.commission_percent or 0) / 100

    @api.depends('schedule_ids.invoice_id')
    def _compute_invoice_count(self):
        for contract in self:
            contract.invoice_count = len(contract.schedule_ids.invoice_id)

    def _compute_access_url(self):
        for contract in self:
            contract.access_url = f'/my/leases/{contract.id}'

    # === ONCHANGE METHODS ===
    @api.onchange('property_id')
    def _onchange_property_id(self):
        if self.property_id and not self.rent_amount:
            self.rent_amount = self.property_id.rent_price

    # === CRUD METHODS ===
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('property.contract') or 'New'
        return super().create(vals_list)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_active(self):
        if any(c.state in ('running', 'expired') for c in self):
            raise UserError(self.env._('Only draft or terminated lease contracts can be deleted.'))

    # === ACTION METHODS ===
    def action_start(self):
        for contract in self:
            if contract.state != 'draft':
                raise UserError(self.env._('Only draft contracts can be started.'))
            if contract.end_date <= contract.start_date:
                raise UserError(self.env._('The end date must be after the start date.'))
            contract._check_no_overlap()
            contract._generate_schedule()
            contract.write({'state': 'running'})
            if contract.property_id.state in ('available', 'reserved'):
                contract.property_id.write({'state': 'rented'})
            contract.message_post(body=self.env._(
                'Lease started. %s rent schedule lines generated.', len(contract.schedule_ids)))

    def action_terminate(self):
        today = fields.Date.context_today(self)
        for contract in self:
            if contract.state != 'running':
                raise UserError(self.env._('Only running leases can be terminated.'))
            contract.schedule_ids.filtered(
                lambda l: not l.invoice_id and l.due_date > today).unlink()
            contract.write({'state': 'terminated', 'termination_date': today})
            contract._release_property()
            contract.message_post(body=self.env._('Lease terminated on %s.',
                                                  format_date(self.env, today)))

    def action_renew(self):
        self.ensure_one()
        if self.state not in ('running', 'expired'):
            raise UserError(self.env._('Only running or expired leases can be renewed.'))
        duration = self.end_date - self.start_date
        new_start = self.end_date + timedelta(days=1)
        renewal = self.create({
            'property_id': self.property_id.id,
            'tenant_id': self.tenant_id.id,
            'rent_amount': self.rent_amount,
            'payment_frequency': self.payment_frequency,
            'commission_user_id': self.commission_user_id.id,
            'commission_percent': self.commission_percent,
            'start_date': new_start,
            'end_date': new_start + duration,
            'notes': self.notes,
        })
        self.message_post(body=self.env._('Renewed as %s.', renewal.name))
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'property.contract',
            'res_id': renewal.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_view_invoices(self):
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_move_out_invoice_type')
        action['domain'] = [('id', 'in', self.schedule_ids.invoice_id.ids)]
        action['context'] = {'default_move_type': 'out_invoice'}
        return action

    # === BUSINESS METHODS ===
    def _check_no_overlap(self):
        for contract in self:
            overlap = self.search_count([
                ('id', '!=', contract.id),
                ('property_id', '=', contract.property_id.id),
                ('state', '=', 'running'),
                ('start_date', '<=', contract.end_date),
                ('end_date', '>=', contract.start_date),
            ])
            if overlap:
                raise UserError(self.env._(
                    'Property %(prop)s already has a running lease overlapping these dates.',
                    prop=contract.property_id.display_name))

    def _generate_schedule(self):
        """Create one rent schedule line per billing period, billed in advance.

        The last period is prorated by days when the lease ends mid-period.
        """
        self.ensure_one()
        self.schedule_ids.unlink()
        months = self.period_months
        lines = []
        period_start = self.start_date
        sequence = 1
        while period_start <= self.end_date:
            next_start = period_start + relativedelta(months=months)
            period_end = min(next_start - timedelta(days=1), self.end_date)
            full_days = (next_start - period_start).days
            days = (period_end - period_start).days + 1
            amount = self.rent_amount * months
            if days < full_days:
                amount = round(amount * days / full_days, 2)
            lines.append({
                'contract_id': self.id,
                'sequence': sequence,
                'due_date': period_start,
                'period_start': period_start,
                'period_end': period_end,
                'amount': amount,
            })
            period_start = next_start
            sequence += 1
        self.env['property.rent.schedule'].create(lines)

    def _release_property(self):
        for contract in self:
            prop = contract.property_id
            if prop.state == 'rented' and not prop.current_contract_id:
                prop.write({'state': 'available'})

    def _get_portal_partner_domain(self, partner):
        return [('tenant_id', '=', partner.id)]

    # === CRON METHODS ===
    @api.model
    def _cron_expire_contracts(self):
        today = fields.Date.context_today(self)
        expired = self.search([('state', '=', 'running'), ('end_date', '<', today)])
        for contract in expired:
            contract.write({'state': 'expired'})
            contract._release_property()
            contract.message_post(body=self.env._('Lease expired.'))

    @api.model
    def _cron_renewal_reminders(self, days_ahead=30):
        today = fields.Date.context_today(self)
        horizon = today + timedelta(days=days_ahead)
        contracts = self.search([
            ('state', '=', 'running'),
            ('end_date', '>=', today),
            ('end_date', '<=', horizon),
        ])
        summary = self.env._('Lease expiring soon: renew or terminate')
        for contract in contracts:
            if contract.activity_ids.filtered(lambda a: a.summary == summary):
                continue
            contract.activity_schedule(
                'mail.mail_activity_data_todo',
                date_deadline=contract.end_date,
                summary=summary,
                user_id=(contract.manager_id or self.env.user).id,
            )


class PropertyRentSchedule(models.Model):
    _name = 'property.rent.schedule'
    _description = 'Rent Schedule Line'
    _order = 'contract_id, sequence, id'

    # === SQL CONSTRAINTS ===
    _amount_positive = models.Constraint('CHECK(amount >= 0)', 'The rent amount cannot be negative.')

    # === FIELDS ===
    contract_id = fields.Many2one('property.contract', required=True, ondelete='cascade',
                                  index=True)
    sequence = fields.Integer(default=1)
    due_date = fields.Date('Due Date', required=True, index=True)
    period_start = fields.Date('Period From', required=True)
    period_end = fields.Date('Period To', required=True)
    currency_id = fields.Many2one(related='contract_id.currency_id')
    amount = fields.Monetary('Amount', currency_field='currency_id', required=True)
    invoice_id = fields.Many2one('account.move', string='Invoice', copy=False, readonly=True,
                                 index=True)
    tenant_id = fields.Many2one(related='contract_id.tenant_id', store=False)
    property_id = fields.Many2one(related='contract_id.property_id', store=False)
    payment_state = fields.Selection(related='invoice_id.payment_state', string='Payment Status')
    state = fields.Selection(
        [('pending', 'Not Invoiced'), ('invoiced', 'Invoiced'),
         ('overdue', 'Overdue'), ('paid', 'Paid')],
        compute='_compute_state', string='Status')

    # === COMPUTE METHODS ===
    @api.depends('invoice_id', 'invoice_id.state', 'invoice_id.payment_state', 'due_date')
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for line in self:
            invoice = line.invoice_id
            if not invoice:
                line.state = 'pending'
            elif invoice.payment_state in ('paid', 'in_payment'):
                line.state = 'paid'
            elif invoice.state == 'posted' and line.due_date and line.due_date < today:
                line.state = 'overdue'
            else:
                line.state = 'invoiced'

    # === ACTION METHODS ===
    def action_open_invoice(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': self.invoice_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    # === BUSINESS METHODS ===
    def _prepare_rent_invoice_vals(self, product):
        self.ensure_one()
        contract = self.contract_id
        label = self.env._('Rent from %(start)s to %(end)s',
                           start=format_date(self.env, self.period_start),
                           end=format_date(self.env, self.period_end))
        return {
            'move_type': 'out_invoice',
            'partner_id': contract.tenant_id.id,
            'company_id': contract.company_id.id,
            'invoice_date': fields.Date.context_today(self),
            'invoice_date_due': self.due_date,
            'invoice_origin': contract.name,
            'invoice_line_ids': [Command.create({
                'product_id': product.id if product else False,
                'name': f"{label} - {contract.property_id.display_name}",
                'quantity': 1,
                'price_unit': self.amount,
            })],
        }

    def _create_rent_invoice(self, product=None):
        for line in self:
            invoice = self.env['account.move'].create(line._prepare_rent_invoice_vals(product))
            line.invoice_id = invoice

    # === CRON METHODS ===
    @api.model
    def _cron_generate_rent_invoices(self):
        """Create a draft rent invoice for each schedule line that has fallen due."""
        today = fields.Date.context_today(self)
        due_lines = self.search([
            ('invoice_id', '=', False),
            ('due_date', '<=', today),
            ('contract_id.state', '=', 'running'),
        ])
        product = self.env.ref('property_rent_sale.product_property_rent', raise_if_not_found=False)
        for line in due_lines:
            try:
                with self.env.cr.savepoint():
                    line._create_rent_invoice(product)
            except UserError as error:
                _logger.warning('Rent invoice skipped for schedule line %s: %s', line.id, error)
