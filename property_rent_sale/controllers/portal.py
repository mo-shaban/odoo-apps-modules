# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
from odoo import http
from odoo.exceptions import AccessError, MissingError
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal, pager as portal_pager


class PropertyPortal(CustomerPortal):

    def _get_tenant_contract(self, contract_id):
        """Return the lease only if it belongs to the logged-in tenant (sudo, after check)."""
        contract = request.env['property.contract'].sudo().browse(contract_id).exists()
        if not contract or contract.tenant_id != request.env.user.partner_id:
            return None
        return contract

    @http.route(['/my/leases', '/my/leases/page/<int:page>'], type='http', auth='user',
                website=True)
    def portal_my_leases(self, page=1, **kw):
        partner = request.env.user.partner_id
        Contract = request.env['property.contract']
        domain = [('tenant_id', '=', partner.id)]
        count = Contract.search_count(domain)
        pager = portal_pager(url='/my/leases', total=count, page=page,
                             step=self._items_per_page)
        contracts = Contract.search(domain, limit=self._items_per_page, offset=pager['offset'])
        values = self._prepare_portal_layout_values()
        values.update({
            'contracts': contracts,
            'pager': pager,
            'page_name': 'leases',
            'default_url': '/my/leases',
        })
        return request.render('property_rent_sale.portal_my_leases', values)

    @http.route(['/my/leases/<int:contract_id>'], type='http', auth='user', website=True)
    def portal_lease_detail(self, contract_id, access_token=None, **kw):
        try:
            contract_sudo = self._document_check_access('property.contract', contract_id,
                                                        access_token=access_token)
        except (AccessError, MissingError):
            return request.redirect('/my')
        requests_sudo = request.env['property.maintenance'].sudo().search(
            [('contract_id', '=', contract_sudo.id)], order='id desc')
        values = self._prepare_portal_layout_values()
        values.update({
            'contract': contract_sudo,
            'maintenance_requests': requests_sudo,
            'page_name': 'lease',
            'token': access_token,
        })
        return request.render('property_rent_sale.portal_lease_detail', values)

    @http.route(['/my/leases/<int:contract_id>/maintenance/new'], type='http', auth='user',
                website=True, methods=['GET'])
    def portal_maintenance_new(self, contract_id, **kw):
        contract = self._get_tenant_contract(contract_id)
        if not contract:
            return request.redirect('/my/leases')
        values = self._prepare_portal_layout_values()
        values.update({
            'contract': contract,
            'error': kw.get('error'),
            'page_name': 'maintenance',
        })
        return request.render('property_rent_sale.portal_maintenance_new', values)

    @http.route(['/my/leases/<int:contract_id>/maintenance/new'], type='http', auth='user',
                website=True, methods=['POST'])
    def portal_maintenance_create(self, contract_id, **post):
        contract = self._get_tenant_contract(contract_id)
        if not contract:
            return request.redirect('/my/leases')
        subject = (post.get('name') or '').strip()
        if not subject:
            return request.redirect(f'/my/leases/{contract.id}/maintenance/new?error=missing')
        priority = post.get('priority') if post.get('priority') in ('0', '1', '2', '3') else '1'
        request.env['property.maintenance'].sudo().create({
            'name': subject,
            'description': (post.get('description') or '').strip(),
            'priority': priority,
            'property_id': contract.property_id.id,
            'contract_id': contract.id,
            'partner_id': request.env.user.partner_id.id,
        })
        return request.redirect('/my/maintenance')

    @http.route(['/my/maintenance', '/my/maintenance/page/<int:page>'], type='http', auth='user',
                website=True)
    def portal_my_maintenance(self, page=1, **kw):
        partner = request.env.user.partner_id
        Maintenance = request.env['property.maintenance']
        domain = [('partner_id', '=', partner.id)]
        count = Maintenance.search_count(domain)
        pager = portal_pager(url='/my/maintenance', total=count, page=page,
                             step=self._items_per_page)
        requests = Maintenance.search(domain, limit=self._items_per_page,
                                      offset=pager['offset'], order='id desc')
        values = self._prepare_portal_layout_values()
        values.update({
            'maintenance_requests': requests,
            'pager': pager,
            'page_name': 'maintenance',
            'default_url': '/my/maintenance',
        })
        return request.render('property_rent_sale.portal_my_maintenance', values)
