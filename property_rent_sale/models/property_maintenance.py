# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models
from odoo.exceptions import UserError


class PropertyMaintenance(models.Model):
    _name = 'property.maintenance'
    _description = 'Maintenance Request'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'portal.mixin']
    _order = 'priority desc, date_request desc, id desc'

    # === FIELDS ===
    name = fields.Char('Subject', required=True, tracking=True)
    ref = fields.Char('Reference', default='New', readonly=True, copy=False, index=True)
    property_id = fields.Many2one('property.property', string='Property', required=True,
                                  tracking=True, index=True)
    contract_id = fields.Many2one('property.contract', string='Lease',
                                  domain="[('property_id', '=', property_id)]")
    partner_id = fields.Many2one('res.partner', string='Requested By', tracking=True,
                                 compute='_compute_partner_id', store=True, readonly=False)
    description = fields.Text('Description')
    priority = fields.Selection(
        [('0', 'Low'), ('1', 'Normal'), ('2', 'High'), ('3', 'Urgent')],
        default='1', tracking=True)
    state = fields.Selection(
        [('new', 'New'), ('in_progress', 'In Progress'), ('done', 'Done'), ('cancelled', 'Cancelled')],
        default='new', required=True, tracking=True, copy=False, index=True)
    vendor_id = fields.Many2one('res.partner', string='Vendor / Technician', tracking=True)
    company_id = fields.Many2one('res.company', required=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id', store=True, readonly=True)
    cost = fields.Monetary('Cost', currency_field='currency_id')
    date_request = fields.Datetime('Requested On', default=fields.Datetime.now, required=True)
    date_done = fields.Datetime('Completed On', copy=False, readonly=True)

    # === SQL CONSTRAINTS ===
    _cost_positive = models.Constraint('CHECK(cost >= 0)', 'The cost cannot be negative.')

    # === COMPUTE METHODS ===
    @api.depends('contract_id.tenant_id')
    def _compute_partner_id(self):
        for request in self:
            if request.contract_id.tenant_id:
                request.partner_id = request.contract_id.tenant_id

    def _compute_access_url(self):
        for request in self:
            request.access_url = f'/my/maintenance/{request.id}'

    # === CRUD METHODS ===
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('ref', 'New') == 'New':
                vals['ref'] = self.env['ir.sequence'].next_by_code('property.maintenance') or 'New'
        return super().create(vals_list)

    # === ACTION METHODS ===
    def action_start(self):
        self._check_state(('new',), self.env._('Only new requests can be started.'))
        self.write({'state': 'in_progress'})

    def action_done(self):
        self._check_state(('new', 'in_progress'), self.env._('This request is already closed.'))
        self.write({'state': 'done', 'date_done': fields.Datetime.now()})

    def action_cancel(self):
        self._check_state(('new', 'in_progress'), self.env._('This request is already closed.'))
        self.write({'state': 'cancelled'})

    def action_reset_to_new(self):
        self.filtered(lambda r: r.state in ('done', 'cancelled')).write({
            'state': 'new', 'date_done': False})

    # === BUSINESS METHODS ===
    def _check_state(self, allowed, message):
        for request in self:
            if request.state not in allowed:
                raise UserError(message)
