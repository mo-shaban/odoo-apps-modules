# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from . import models
from . import controllers
from . import report


def post_init_hook(env):
    """On install, make the property listing the website home page (only where none is set)."""
    env['website'].search([('homepage_url', 'in', (False, '', '/properties'))]).write(
        {'homepage_url': '/property-home'})
    env['property.site.seed'].seed()
