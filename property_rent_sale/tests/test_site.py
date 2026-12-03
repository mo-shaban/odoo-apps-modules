# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from datetime import date

from odoo.exceptions import ValidationError
from odoo.tests import HttpCase, tagged
from odoo.tests.common import TransactionCase


class TestSiteModels(TransactionCase):

    def test_colors_must_be_hex(self):
        setting = self.env['property.site.setting'].get_site()
        with self.assertRaises(ValidationError):
            setting.primary_color = 'blue'
        with self.assertRaises(ValidationError):
            setting.footer_bg_color = '#12345'
        setting.primary_color = '#A1b2C3'  # valid, mixed case

    def test_page_slug_rules(self):
        with self.assertRaises(ValidationError):
            self.env['property.site.page'].create({'name': 'Bad', 'slug': 'Bad Slug!'})
        page = self.env['property.site.page'].create({'name': 'Good', 'slug': 'good-page-2'})
        self.assertEqual(page.slug, 'good-page-2')

    def test_header_link_syncs_website_menu(self):
        main_menu = self.env.ref('website.main_menu')
        link = self.env['property.site.link'].create({
            'name': 'Sync Test Menu', 'url': '/sync-test', 'location': 'header', 'sequence': 90})
        self.assertTrue(link.menu_id)
        self.assertEqual(link.menu_id.parent_id, main_menu)
        self.assertEqual(link.menu_id.url, '/sync-test')
        menu_id = link.menu_id.id
        link.location = 'footer_legal'
        self.assertFalse(link.menu_id)
        self.assertFalse(self.env['website.menu'].browse(menu_id).exists())

    def test_seed_is_idempotent(self):
        links_before = self.env['property.site.link'].search_count([])
        pages_before = self.env['property.site.page'].search_count([])
        self.env['property.site.seed'].seed()
        self.assertEqual(self.env['property.site.link'].search_count([]), links_before)
        self.assertEqual(self.env['property.site.page'].search_count([]), pages_before)

    def test_copyright_includes_current_year(self):
        text = self.env['property.site.setting'].get_site().get_copyright()
        self.assertIn(str(date.today().year), text)


@tagged('post_install', '-at_install')
class TestSiteWebsite(HttpCase):

    def test_theme_color_change_reaches_every_page(self):
        self.env['property.site.setting'].get_site().primary_color = '#ff0000'
        page = self.url_open('/property-home').text
        self.assertIn('--prs-brand: #ff0000;', page)
        self.assertIn('--prs-brand-dark:', page)

    def test_footer_links_are_dynamic(self):
        link = self.env['property.site.link'].create({
            'name': 'Zebra Footer Link', 'url': '/zebra-footer', 'location': 'footer_explore'})
        self.assertIn('Zebra Footer Link', self.url_open('/property-home').text)
        link.active = False
        self.assertNotIn('Zebra Footer Link', self.url_open('/property-home').text)

    def test_about_page_is_served_and_editable(self):
        response = self.url_open('/p/about-us')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Who we are', response.text)
        page = self.env['property.site.page'].search([('slug', '=', 'about-us')])
        page.body = '<p>Updated About text XYZ</p>'
        self.assertIn('Updated About text XYZ', self.url_open('/p/about-us').text)

    def test_unpublished_or_unknown_page_is_404(self):
        self.assertEqual(self.url_open('/p/does-not-exist').status_code, 404)
        page = self.env['property.site.page'].create({'name': 'Hidden', 'slug': 'hidden-page-test', 'active': False})
        self.assertEqual(self.url_open(f'/p/{page.slug}').status_code, 404)

    def test_contact_page_shows_contact_details(self):
        self.env['property.site.setting'].get_site().phone = '+966 11 123 4567'
        page = self.url_open('/p/contact').text
        self.assertIn('+966 11 123 4567', page)
        self.assertIn('Contact us', page)
