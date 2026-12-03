# Part of Property Rent & Sale. See LICENSE file for full copyright and licensing details.
import hashlib
import secrets
import uuid
from datetime import timedelta

from odoo import api, fields, models


class PropertyApiToken(models.Model):
    """Access and refresh tokens for the mobile API.

    Only a SHA-256 hash of each token is stored, never the token itself. Every login starts a
    token "family" (one access + one refresh token). Refresh rotates the pair within the same
    family; re-using a refresh token that was already rotated revokes the whole family.
    """
    _name = 'property.api.token'
    _description = 'Property API Token'
    _order = 'id desc'

    ACCESS_TTL = timedelta(hours=1)
    REFRESH_TTL = timedelta(days=30)

    _token_hash_unique = models.Constraint('UNIQUE(token_hash)', 'Duplicate token.')

    user_id = fields.Many2one('res.users', required=True, ondelete='cascade', index=True)
    kind = fields.Selection([('access', 'Access'), ('refresh', 'Refresh')], required=True)
    token_hash = fields.Char(required=True, index=True, copy=False)
    family = fields.Char(required=True, index=True)
    device = fields.Char('Device')
    expires_at = fields.Datetime(required=True, index=True)
    revoked = fields.Boolean(default=False, index=True)

    @api.model
    def _hash(self, raw):
        return hashlib.sha256(raw.encode('utf-8')).hexdigest()

    @api.model
    def _issue(self, user, device='', family=None):
        """Create a new access + refresh pair. Returns the raw tokens (shown once)."""
        family = family or uuid.uuid4().hex
        now = fields.Datetime.now()
        access_raw = secrets.token_urlsafe(32)
        refresh_raw = secrets.token_urlsafe(48)
        self.create([
            {'user_id': user.id, 'kind': 'access', 'token_hash': self._hash(access_raw),
             'family': family, 'device': device, 'expires_at': now + self.ACCESS_TTL},
            {'user_id': user.id, 'kind': 'refresh', 'token_hash': self._hash(refresh_raw),
             'family': family, 'device': device, 'expires_at': now + self.REFRESH_TTL},
        ])
        return {
            'access': access_raw,
            'refresh': refresh_raw,
            'access_ttl': int(self.ACCESS_TTL.total_seconds()),
            'refresh_ttl': int(self.REFRESH_TTL.total_seconds()),
        }

    @api.model
    def _find(self, raw, kind=None):
        if not raw:
            return self.browse()
        domain = [('token_hash', '=', self._hash(raw))]
        if kind:
            domain.append(('kind', '=', kind))
        return self.search(domain, limit=1)

    @api.model
    def _find_valid(self, raw, kind):
        """Return the token record if it is usable right now, else an empty recordset."""
        token = self._find(raw, kind)
        if not token or token.revoked or token.expires_at <= fields.Datetime.now():
            return self.browse()
        return token

    @api.model
    def _revoke_family(self, family):
        self.search([('family', '=', family), ('revoked', '=', False)]).write({'revoked': True})

    @api.model
    def _rotate(self, raw):
        """Exchange a refresh token for a new pair.

        Returns (pair, reason). reason is None on success, otherwise one of
        'invalid', 'reused' or 'expired'.
        """
        token = self._find(raw, 'refresh')
        if not token:
            return None, 'invalid'
        if token.revoked:
            # A rotated refresh token was presented again: treat the session as compromised.
            self._revoke_family(token.family)
            return None, 'reused'
        if token.expires_at <= fields.Datetime.now():
            return None, 'expired'
        token.revoked = True
        self.search([('family', '=', token.family), ('kind', '=', 'access')]).write({'revoked': True})
        pair = self._issue(token.user_id, device=token.device, family=token.family)
        return pair, None

    @api.model
    def _cron_purge_expired(self):
        cutoff = fields.Datetime.now() - timedelta(days=1)
        self.search([('expires_at', '<', cutoff)]).unlink()
