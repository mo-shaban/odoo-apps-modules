# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from datetime import timedelta

from odoo import Command, api, fields, models
from odoo.exceptions import UserError


class PropertySale(models.Model):
    _name = 'property.sale'
    _description = 'Property Sale'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    # === SQL CONSTRAINTS ===
    _sale_price_positive = models.Constraint(
        'CHECK(sale_price > 0)', 'The sale price must be greater than zero.')
    _deposit_positive = models.Constraint(
        'CHECK(deposit_amount >= 0)', 'The deposit cannot be negative.')

    # === FIELDS ===
    name = fields.Char('Reference', default='New', readonly=True, copy=False, index=True)
    property_id = fields.Many2one('property.property', string='Property', required=True,
                                  tracking=True, index=True,
                                  domain="[('usage', 'in', ('sale', 'both'))]")
    buyer_id = fields.Many2one('res.partner', string='Buyer', required=True, tracking=True)
    date = fields.Date('Sale Date', default=fields.Date.context_today, required=True)
    company_id = fields.Many2one('res.company', required=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id', store=True, readonly=True)
    sale_price = fields.Monetary('Sale Price', currency_field='currency_id', required=True,
                                 tracking=True)
    deposit_amount = fields.Monetary('Down Payment', currency_field='currency_id', default=0.0,
                                     tracking=True,
                                     help='Partial payment due up front. The balance is '
                                          'invoiced separately.')
    balance_amount = fields.Monetary('Balance', currency_field='currency_id',
                                     compute='_compute_amounts')
    amount_paid = fields.Monetary('Paid So Far', currency_field='currency_id',
                                  compute='_compute_amounts')
    state = fields.Selection(
        [('draft', 'Draft'), ('confirmed', 'Reserved'), ('invoiced', 'Invoiced'),
         ('done', 'Sold'), ('cancelled', 'Cancelled')],
        default='draft', required=True, tracking=True, copy=False, index=True)
    deposit_invoice_id = fields.Many2one('account.move', string='Down Payment Invoice',
                                         copy=False, readonly=True)
    balance_invoice_id = fields.Many2one('account.move', string='Balance Invoice',
                                         copy=False, readonly=True)
    commission_user_id = fields.Many2one('res.users', string='Broker / Salesperson',
                                         tracking=True)
    commission_percent = fields.Float('Commission (%)', tracking=True)
    commission_amount = fields.Monetary('Commission Amount', currency_field='currency_id',
                                        compute='_compute_commission', store=True)
    notes = fields.Text('Notes')

    # === COMPUTE METHODS ===
    @api.depends('sale_price', 'deposit_amount',
                 'deposit_invoice_id.amount_total', 'deposit_invoice_id.amount_residual',
                 'balance_invoice_id.amount_total', 'balance_invoice_id.amount_residual')
    def _compute_amounts(self):
        for sale in self:
            paid = 0.0
            for invoice in (sale.deposit_invoice_id | sale.balance_invoice_id):
                paid += invoice.amount_total - invoice.amount_residual
            sale.amount_paid = paid
            sale.balance_amount = sale.sale_price - paid

    @api.depends('sale_price', 'commission_percent')
    def _compute_commission(self):
        for sale in self:
            sale.commission_amount = sale.sale_price * (sale.commission_percent or 0) / 100

    # === CONSTRAINT METHODS ===
    @api.constrains('deposit_amount', 'sale_price')
    def _check_deposit_within_price(self):
        for sale in self:
            if sale.deposit_amount > sale.sale_price:
                raise UserError(self.env._('The down payment cannot exceed the sale price.'))

    # === CRUD METHODS ===
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('property.sale') or 'New'
        return super().create(vals_list)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_invoiced(self):
        if any(sale.state not in ('draft', 'cancelled') for sale in self):
            raise UserError(self.env._('Only draft or cancelled sales can be deleted.'))

    # === ACTION METHODS ===
    def action_confirm(self):
        for sale in self:
            if sale.state != 'draft':
                raise UserError(self.env._('Only draft sales can be confirmed.'))
            if sale.property_id.state not in ('available', 'reserved'):
                raise UserError(self.env._(
                    'Property %s is not available for sale.', sale.property_id.display_name))
            sale.write({'state': 'confirmed'})
            sale.property_id.write({'state': 'reserved'})
            sale.message_post(body=self.env._('Sale reserved for %s.', sale.buyer_id.display_name))

    def action_create_invoices(self):
        product = self.env.ref('property_rent_sale.product_property_sale', raise_if_not_found=False)
        for sale in self:
            if sale.state != 'confirmed':
                raise UserError(self.env._('Confirm the sale before invoicing it.'))
            vals_list = []
            if sale.deposit_amount:
                vals_list.append(sale._prepare_invoice_vals(
                    product, sale.deposit_amount, self.env._('Down payment'), sale.date))
            balance = sale.sale_price - sale.deposit_amount
            if balance:
                vals_list.append(sale._prepare_invoice_vals(
                    product, balance, self.env._('Balance of property sale'),
                    sale.date + timedelta(days=30)))
            invoices = self.env['account.move'].create(vals_list)
            if sale.deposit_amount:
                sale.deposit_invoice_id = invoices[0]
            if balance:
                sale.balance_invoice_id = invoices[-1]
            sale.write({'state': 'invoiced'})
            sale.message_post(body=self.env._('Invoices created.'))

    def action_mark_sold(self):
        for sale in self:
            if sale.state != 'invoiced':
                raise UserError(self.env._('Only invoiced sales can be completed.'))
            if sale.currency_id.compare_amounts(sale.amount_paid, sale.sale_price) < 0:
                raise UserError(self.env._(
                    'The full sale price has not been paid yet. Outstanding: %s',
                    sale.currency_id.format(sale.sale_price - sale.amount_paid)))
            sale.write({'state': 'done'})
            sale.property_id.write({'state': 'sold'})
            sale.message_post(body=self.env._('Sale completed. Property marked as sold.'))

    def _prepare_invoice_vals(self, product, amount, label, due_date):
        self.ensure_one()
        return {
            'move_type': 'out_invoice',
            'partner_id': self.buyer_id.id,
            'company_id': self.company_id.id,
            'invoice_date': fields.Date.context_today(self),
            'invoice_date_due': due_date,
            'invoice_origin': self.name,
            'invoice_line_ids': [Command.create({
                'product_id': product.id if product else False,
                'name': f"{label} - {self.property_id.display_name}",
                'quantity': 1,
                'price_unit': amount,
            })],
        }

    def action_open_deposit(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': self.deposit_invoice_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_cancel(self):
        for sale in self:
            posted = (sale.deposit_invoice_id | sale.balance_invoice_id).filtered(
                lambda m: m.state == 'posted')
            if posted:
                raise UserError(self.env._(
                    'Cancel or reverse the posted invoices before cancelling this sale.'))
            was_reserved = sale.state in ('confirmed', 'invoiced')
            sale.write({'state': 'cancelled'})
            if was_reserved and sale.property_id.state == 'reserved':
                others = self.search_count([
                    ('property_id', '=', sale.property_id.id),
                    ('state', 'in', ('confirmed', 'invoiced')),
                    ('id', '!=', sale.id),
                ])
                if not others:
                    sale.property_id.write({'state': 'available'})
            sale.message_post(body=self.env._('Sale cancelled.'))

    def action_reset_to_draft(self):
        self.filtered(lambda s: s.state == 'cancelled').write({'state': 'draft'})
