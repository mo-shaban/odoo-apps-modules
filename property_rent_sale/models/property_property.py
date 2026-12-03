# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models
from odoo.exceptions import UserError


class PropertyType(models.Model):
    _name = 'property.type'
    _description = 'Property Type'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)


class PropertyAmenity(models.Model):
    _name = 'property.amenity'
    _description = 'Property Amenity'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)


class PropertyProperty(models.Model):
    _name = 'property.property'
    _description = 'Property'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'image.mixin', 'website.published.mixin']
    _order = 'id desc'

    # === SQL CONSTRAINTS ===
    _rent_price_positive = models.Constraint(
        'CHECK(rent_price >= 0)', 'The monthly rent cannot be negative.')
    _sale_price_positive = models.Constraint(
        'CHECK(sale_price >= 0)', 'The sale price cannot be negative.')
    _area_positive = models.Constraint(
        'CHECK(area >= 0)', 'The area cannot be negative.')

    # === FIELDS ===
    name = fields.Char('Property Name', required=True, tracking=True)
    ref = fields.Char('Reference', readonly=True, copy=False, index=True)
    active = fields.Boolean(default=True)
    type_id = fields.Many2one('property.type', string='Type', tracking=True)
    usage = fields.Selection(
        [('rent', 'For Rent'), ('sale', 'For Sale'), ('both', 'Rent or Sale')],
        string='Offered For', default='rent', required=True, tracking=True)
    state = fields.Selection(
        [('available', 'Available'), ('reserved', 'Reserved'), ('rented', 'Rented'),
         ('sold', 'Sold'), ('unavailable', 'Unavailable')],
        default='available', required=True, tracking=True, copy=False, index=True)
    owner_id = fields.Many2one('res.partner', string='Owner / Landlord', tracking=True)
    manager_id = fields.Many2one('res.users', string='Property Manager',
                                 default=lambda self: self.env.user, tracking=True)

    # Address
    street = fields.Char('Street')
    street2 = fields.Char('Street 2')
    city = fields.Char('City')
    zip_code = fields.Char('ZIP')
    country_id = fields.Many2one('res.country', string='Country',
                                 default=lambda self: self.env.company.country_id)

    # Characteristics
    bedrooms = fields.Integer('Bedrooms')
    bathrooms = fields.Integer('Bathrooms')
    area = fields.Float('Area (m²)')
    floor = fields.Integer('Floor')
    year_built = fields.Integer('Year Built')
    amenity_ids = fields.Many2many('property.amenity', string='Amenities')
    district = fields.Char('Area / District', index=True, tracking=True)
    furnished = fields.Selection(
        [('furnished', 'Furnished'), ('semi', 'Semi-furnished'), ('unfurnished', 'Unfurnished')],
        default='unfurnished', string='Furnishing', tracking=True)
    parking = fields.Integer('Parking Spaces')
    latitude = fields.Float('Latitude', digits=(10, 6))
    longitude = fields.Float('Longitude', digits=(10, 6))
    agent_id = fields.Many2one('res.users', string='Listing Agent', tracking=True,
                               default=lambda self: self.env.user)
    is_featured = fields.Boolean('Featured on Homepage', tracking=True)
    listed_date = fields.Date('Listed On', default=fields.Date.context_today)
    image_ids = fields.One2many('property.image', 'property_id', string='Gallery')
    description = fields.Html('Description', sanitize_attributes=True)

    # Pricing
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id', store=True, readonly=True)
    rent_price = fields.Monetary('Monthly Rent', currency_field='currency_id', tracking=True)
    sale_price = fields.Monetary('Sale Price', currency_field='currency_id', tracking=True)
    deposit_months = fields.Integer('Security Deposit (months of rent)', default=1)

    # Relations
    contract_ids = fields.One2many('property.contract', 'property_id', string='Contracts')
    sale_ids = fields.One2many('property.sale', 'property_id', string='Sales')
    maintenance_ids = fields.One2many('property.maintenance', 'property_id', string='Maintenance')
    current_contract_id = fields.Many2one('property.contract', string='Current Lease',
                                          compute='_compute_current_contract')
    current_tenant_id = fields.Many2one('res.partner', string='Current Tenant',
                                        compute='_compute_current_contract')
    contract_count = fields.Integer(compute='_compute_counts')
    inquiry_count = fields.Integer(compute='_compute_counts')
    sale_count = fields.Integer(compute='_compute_counts')
    maintenance_count = fields.Integer(compute='_compute_counts')

    # === COMPUTE METHODS ===
    @api.depends('contract_ids.state', 'contract_ids.tenant_id')
    def _compute_current_contract(self):
        for prop in self:
            running = prop.contract_ids.filtered(lambda c: c.state == 'running')[:1]
            prop.current_contract_id = running
            prop.current_tenant_id = running.tenant_id

    @api.depends('contract_ids', 'sale_ids', 'maintenance_ids')
    def _compute_counts(self):
        Inquiry = self.env['property.inquiry']
        for prop in self:
            prop.inquiry_count = Inquiry.search_count([('property_id', '=', prop.id)]) if prop.id else 0
            prop.contract_count = len(prop.contract_ids)
            prop.sale_count = len(prop.sale_ids)
            prop.maintenance_count = len(prop.maintenance_ids)

    def _compute_website_url(self):
        for prop in self:
            prop.website_url = f'/properties/{prop.id}' if prop.id else '#'

    # === CRUD METHODS ===
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('ref'):
                vals['ref'] = self.env['ir.sequence'].next_by_code('property.property') or '/'
        return super().create(vals_list)

    # === ACTION METHODS ===
    def action_set_available(self):
        self._check_not_occupied()
        self.write({'state': 'available'})

    def action_set_unavailable(self):
        self.write({'state': 'unavailable'})

    def action_view_contracts(self):
        return self._action_open_related('property_rent_sale.action_property_contract',
                                         self.contract_ids.ids)

    def action_view_sales(self):
        return self._action_open_related('property_rent_sale.action_property_sale',
                                         self.sale_ids.ids)

    def action_view_inquiries(self):
        return self._action_open_related('property_rent_sale.action_property_inquiry',
                                         self.env['property.inquiry'].search(
                                             [('property_id', 'in', self.ids)]).ids)

    def action_view_maintenance(self):
        return self._action_open_related('property_rent_sale.action_property_maintenance',
                                         self.maintenance_ids.ids)

    def _action_open_related(self, action_xmlid, ids):
        action = self.env['ir.actions.act_window']._for_xml_id(action_xmlid)
        action['domain'] = [('id', 'in', ids)]
        return action

    # === SHARED SEARCH (website and API use the same rules) ===
    @api.model
    def _published_domain(self):
        return [('is_published', '=', True), ('active', '=', True),
                ('state', 'in', ('available', 'reserved'))]

    @staticmethod
    def _as_number(value):
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return 0.0

    @api.model
    def _search_domain_from_params(self, params, amenity_ids=()):
        """Build the public search domain from query/body parameters.

        Returns (domain, price_field). The price field depends on the purpose filter.
        """
        domain = self._published_domain()
        usage = params.get('usage')
        price_field = 'rent_price'
        if usage == 'rent':
            domain.append(('usage', 'in', ('rent', 'both')))
        elif usage == 'sale':
            domain.append(('usage', 'in', ('sale', 'both')))
            price_field = 'sale_price'
        if str(params.get('type_id') or '').isdigit():
            domain.append(('type_id', '=', int(params['type_id'])))
        if str(params.get('bedrooms') or '').isdigit():
            domain.append(('bedrooms', '>=', int(params['bedrooms'])))
        if str(params.get('bathrooms') or '').isdigit():
            domain.append(('bathrooms', '>=', int(params['bathrooms'])))
        if str(params.get('parking') or '').isdigit():
            domain.append(('parking', '>=', int(params['parking'])))
        if params.get('furnished') in ('furnished', 'semi', 'unfurnished'):
            domain.append(('furnished', '=', params['furnished']))
        if params.get('district'):
            domain.append(('district', '=', params['district']))
        for key, field, op in (('min_price', price_field, '>='), ('max_price', price_field, '<='),
                               ('area_min', 'area', '>='), ('area_max', 'area', '<=')):
            value = self._as_number(params.get(key))
            if value:
                domain.append((field, op, value))
        for amenity_id in amenity_ids:  # a listing must have every selected feature
            domain.append(('amenity_ids', 'in', [amenity_id]))
        query = (params.get('q') or '').strip()
        if query:
            domain += ['|', '|', '|', ('name', 'ilike', query), ('city', 'ilike', query),
                       ('district', 'ilike', query), ('street', 'ilike', query)]
        return domain, price_field

    # === BUSINESS METHODS ===
    def _check_not_occupied(self):
        if any(prop.current_contract_id for prop in self):
            raise UserError(self.env._(
                'A property with a running lease cannot be made available. '
                'Terminate or expire the lease first.'))
