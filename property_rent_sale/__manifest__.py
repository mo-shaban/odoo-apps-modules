# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
{
    'name': 'Property Rent & Sale',
    'version': '20.0.2.0.5',
    'category': 'Real Estate/Property',
    'summary': 'Rent and sell property: leases, invoices, sales, maintenance and a public website.',
    'description': """
Property Rent & Sale
====================
* Property register: units, type, usage (rent / sale / both), price, photos, amenities.
* Lease contracts with automatic rent schedule and monthly / quarterly / yearly billing.
* Automatic rent invoice generation, contract expiry and renewal reminders.
* Property sales with deposit (partial payment) and balance invoicing.
* Maintenance requests with vendors and cost tracking.
* Broker / salesperson commissions on leases and sales.
* Public website: searchable property listing, property pages, enquiry form.
* Tenant portal: view leases, rent schedule, and raise maintenance requests.
""",
    'author': 'Mohamed Shaban',
    'support': 'muahmmedshaban153@gmail.com',
    'license': 'OPL-1',
    'depends': [
        'account',
        'mail',
        'website',
        'portal',
    ],
    'data': [
        'security/property_security.xml',
        'data/sequence_data.xml',
        'data/property_data.xml',
        'data/cron_data.xml',
        'views/property_views.xml',
        'views/contract_views.xml',
        'views/sale_views.xml',
        'views/maintenance_views.xml',
        'views/inquiry_views.xml',
        'views/site_views.xml',
        'views/dashboard_views.xml',
        'views/menus.xml',
        'views/site_templates.xml',
        'views/website_templates.xml',
        'views/portal_templates.xml',
        'report/contract_report.xml',
        'security/ir.access.csv',
    ],
    'assets': {
        'web.assets_frontend': [
            'property_rent_sale/static/src/css/property_website.css',
            'property_rent_sale/static/src/js/property_website.js',
        ],
        'web.assets_backend': [
            'property_rent_sale/static/src/css/dashboard.css',
            'property_rent_sale/static/src/js/dashboard/dashboard.js',
            'property_rent_sale/static/src/xml/dashboard.xml',
        ],
    },
    'demo': [
        'demo/demo_data.xml',
    ],
    'images': [
        'static/description/banner.png',
        'static/description/icon.png',
        'static/description/screenshot_home.png',
        'static/description/screenshot_listing.png',
        'static/description/screenshot_property.png',
        'static/description/screenshot_dashboard.png',
    ],
    'post_init_hook': 'post_init_hook',
    'price': 249.00,
    'currency': 'USD',
    'application': True,
    'installable': True,
    'auto_install': False,
}
