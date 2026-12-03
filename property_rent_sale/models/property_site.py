# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError

HEX_COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')


class PropertySiteSetting(models.Model):
    """Brand, colours and footer details for the public website. One record is used."""
    _name = 'property.site.setting'
    _description = 'Website Settings'

    name = fields.Char(default='Website Settings', required=True)
    brand_name = fields.Char('Brand Name', translate=True,
                             help='Shown in the footer and greetings. Leave empty to use the company name.')
    tagline = fields.Char('Tagline', translate=True)
    footer_about = fields.Text('Footer Description', translate=True)
    copyright_text = fields.Char('Copyright Text', translate=True,
                                 help='Shown at the bottom of the footer. The year is added automatically.')
    show_contact_in_footer = fields.Boolean('Show contact details in footer', default=True)

    phone = fields.Char('Phone')
    email = fields.Char('Email')
    address = fields.Text('Address')
    working_hours = fields.Char('Working Hours', translate=True)
    whatsapp = fields.Char('WhatsApp Number', help='Digits with country code, e.g. 966500000000')

    facebook_url = fields.Char('Facebook URL')
    x_url = fields.Char('X (Twitter) URL')
    instagram_url = fields.Char('Instagram URL')
    linkedin_url = fields.Char('LinkedIn URL')
    youtube_url = fields.Char('YouTube URL')

    # ----- colours (hex, e.g. #1f4fd8) -----
    primary_color = fields.Char('Primary Color', default='#142C3D')
    accent_color = fields.Char('Accent Color (rent)', default='#23856D')
    sale_color = fields.Char('Sale Color', default='#C5A46D')
    navy_color = fields.Char('Hero Dark Color', default='#142C3D')
    header_bg_color = fields.Char('Header Background', default='#FFFFFF')
    header_text_color = fields.Char('Header Text', default='#202B33')
    footer_bg_color = fields.Char('Footer Background', default='#142C3D')
    footer_text_color = fields.Char('Footer Text', default='#E7E9EC')
    footer_link_color = fields.Char('Footer Link', default='#C5A46D')

    COLOR_FIELDS = ('primary_color', 'accent_color', 'sale_color', 'navy_color', 'header_bg_color',
                    'header_text_color', 'footer_bg_color', 'footer_text_color', 'footer_link_color')

    @api.constrains(*COLOR_FIELDS)
    def _check_colors(self):
        for record in self:
            for field_name in self.COLOR_FIELDS:
                value = record[field_name]
                if value and not HEX_COLOR.match(value):
                    raise ValidationError(self.env._(
                        'Color "%(field)s" must be a hex value like #1f4fd8.',
                        field=self._fields[field_name].string))

    @api.model
    def get_site(self):
        """The single settings record (created with defaults on first use)."""
        record = self.sudo().search([], limit=1)
        if not record:
            record = self.sudo().create({})
        return record

    @api.model
    def get_brand_name(self):
        return self.get_site().brand_name or self.env.company.name

    def get_formview_action(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'current'}

    def get_copyright(self):
        """Footer copyright line with the current year."""
        self.ensure_one()
        from datetime import date  # local import keeps the module import light
        name = self.copyright_text or self.brand_name or self.env.company.name or ''
        return f'© {date.today().year} {name}'.strip()

    @staticmethod
    def _darken(hex_color, amount=0.14):
        try:
            r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
        except (TypeError, ValueError, IndexError):
            return '#0D1F2B'
        f = 1 - amount
        return '#%02x%02x%02x' % (int(r * f), int(g * f), int(b * f))

    @api.model
    def _css_vars(self, site):
        return {
            '--prs-brand': site.primary_color,
            '--prs-brand-dark': self._darken(site.primary_color),
            '--prs-rent': site.accent_color,
            '--prs-sale': site.sale_color,
            '--prs-navy': site.navy_color,
            '--prs-header-bg': site.header_bg_color,
            '--prs-header-text': site.header_text_color,
            '--prs-footer-bg': site.footer_bg_color,
            '--prs-footer-text': site.footer_text_color,
            '--prs-footer-link': site.footer_link_color,
        }


class PropertySiteLink(models.Model):
    """A navigation link, shown in the header menu and/or in one of the footer columns."""
    _name = 'property.site.link'
    _description = 'Website Link'
    _order = 'location, sequence, id'

    name = fields.Char('Label', required=True, translate=True)
    url = fields.Char('URL', required=True,
                      help='Internal path such as /properties, or a full https:// address.')
    location = fields.Selection([
        ('header', 'Header menu'),
        ('footer_explore', 'Footer: Explore'),
        ('footer_company', 'Footer: Company'),
        ('footer_legal', 'Footer: Legal'),
    ], required=True, default='footer_explore')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    open_in_new_tab = fields.Boolean('Open in new tab')
    menu_id = fields.Many2one('website.menu', copy=False, ondelete='set null')

    @api.model_create_multi
    def create(self, vals_list):
        links = super().create(vals_list)
        links._sync_header_menu()
        return links

    def write(self, vals):
        result = super().write(vals)
        self._sync_header_menu()
        return result

    def unlink(self):
        self._remove_header_menu()
        return super().unlink()

    def _sync_header_menu(self):
        """Keep the website header menu in step with the header links."""
        main_menu = self.env.ref('website.main_menu', raise_if_not_found=False)
        if not main_menu:
            return
        for link in self:
            wants_menu = link.active and link.location == 'header'
            if wants_menu:
                values = {'name': link.name, 'url': link.url, 'sequence': link.sequence,
                          'parent_id': main_menu.id}
                if link.menu_id:
                    link.menu_id.sudo().write(values)
                else:
                    link.sudo().menu_id = self.env['website.menu'].sudo().create(values)
            elif link.menu_id:
                link.menu_id.sudo().unlink()
                link.sudo().menu_id = False

    def _remove_header_menu(self):
        for link in self:
            if link.menu_id:
                link.menu_id.sudo().unlink()


class PropertySitePage(models.Model):
    """A content page, such as About us or Privacy Policy, managed from the backend."""
    _name = 'property.site.page'
    _description = 'Website Page'
    _order = 'sequence, id'

    _slug_unique = models.Constraint('UNIQUE(slug)', 'Each page needs a unique address (slug).')

    name = fields.Char('Page Title', required=True, translate=True)
    slug = fields.Char('Address (slug)', required=True, index=True,
                       help='Lowercase letters, digits and hyphens. The page is shown at /p/<slug>.')
    meta_description = fields.Char('Search Description', translate=True)
    body = fields.Html('Content', translate=True, sanitize_attributes=True)
    show_contact = fields.Boolean('Show contact details below content',
                                  help='Adds the phone, email, address and hours from Website Settings.')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    def action_view_page(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_url', 'url': f'/p/{self.slug}', 'target': 'new'}

    @api.constrains('slug')
    def _check_slug(self):
        for page in self:
            if not re.match(r'^[a-z0-9]+(?:-[a-z0-9]+)*$', page.slug or ''):
                raise ValidationError(self.env._(
                    'The address may only contain lowercase letters, digits and single hyphens.'))


class PropertySiteSeed(models.AbstractModel):
    """Starter content so a new site has working links and pages. Runs once on install
    and on upgrade, and only when no links or pages exist yet."""
    _name = 'property.site.seed'
    _description = 'Website Starter Content'

    @api.model
    def seed(self):
        Link = self.env['property.site.link'].sudo()
        Page = self.env['property.site.page'].sudo()
        setting = self.env['property.site.setting'].get_site()
        if not setting.footer_about:
            setting.footer_about = ('We help people find homes to rent and properties to buy, '
                                    'with verified listings and trusted agents.')
        if not setting.copyright_text:
            setting.copyright_text = 'All rights reserved.'
        main_menu = self.env.ref('website.main_menu', raise_if_not_found=False)
        if main_menu:
            # The header "Home" link comes from the links below, so drop Odoo's default one.
            main_menu.child_id.filtered(lambda m: m.url == '/').sudo().unlink()
        if Link.search_count([]) == 0:
            Link.create([
                {'name': 'Home', 'url': '/property-home', 'location': 'header', 'sequence': 10},
                {'name': 'Properties', 'url': '/properties', 'location': 'header', 'sequence': 20},
                {'name': 'For rent', 'url': '/properties?usage=rent', 'location': 'header', 'sequence': 30},
                {'name': 'For sale', 'url': '/properties?usage=sale', 'location': 'header', 'sequence': 40},
                {'name': 'About us', 'url': '/p/about-us', 'location': 'header', 'sequence': 50},
                {'name': 'Contact', 'url': '/p/contact', 'location': 'header', 'sequence': 60},
                {'name': 'List your property', 'url': '/list-your-property', 'location': 'header', 'sequence': 70},
                {'name': 'Properties', 'url': '/properties', 'location': 'footer_explore', 'sequence': 10},
                {'name': 'For rent', 'url': '/properties?usage=rent', 'location': 'footer_explore', 'sequence': 20},
                {'name': 'For sale', 'url': '/properties?usage=sale', 'location': 'footer_explore', 'sequence': 30},
                {'name': 'List your property', 'url': '/list-your-property', 'location': 'footer_explore', 'sequence': 40},
                {'name': 'About us', 'url': '/p/about-us', 'location': 'footer_company', 'sequence': 10},
                {'name': 'Contact', 'url': '/p/contact', 'location': 'footer_company', 'sequence': 20},
                {'name': 'Privacy policy', 'url': '/p/privacy-policy', 'location': 'footer_legal', 'sequence': 10},
                {'name': 'Terms of use', 'url': '/p/terms-of-use', 'location': 'footer_legal', 'sequence': 20},
            ])
        if Page.search_count([]) == 0:
            Page.create([
                {'name': 'About us', 'slug': 'about-us', 'sequence': 10,
                 'meta_description': 'Learn about our company and how we help you find property.',
                 'body': ('<h2>Who we are</h2>'
                          '<p>We connect people with homes to rent and properties to buy. Our team of '
                          'local agents checks every listing so you can search with confidence.</p>'
                          '<h2>What we offer</h2>'
                          '<ul><li>Verified listings with real photos</li>'
                          '<li>Local agents for viewings and advice</li>'
                          '<li>Tools to list and manage your own property</li></ul>'
                          '<p><em>Edit this page in Configuration &gt; Website &gt; Website Pages.</em></p>')},
                {'name': 'Contact us', 'slug': 'contact', 'sequence': 20, 'show_contact': True,
                 'body': ('<p>Questions about a property or want to list yours? '
                          'Reach our team using the details below, or send a request from any property page.</p>')},
                {'name': 'Privacy policy', 'slug': 'privacy-policy', 'sequence': 30,
                 'body': ('<p>This page describes how we collect and use your personal data when you use '
                          'this website. Replace this text with your approved privacy policy before launch.</p>')},
                {'name': 'Terms of use', 'slug': 'terms-of-use', 'sequence': 40,
                 'body': ('<p>These terms govern your use of this website. Replace this text with your '
                          'approved terms before launch.</p>')},
            ])
        return True
