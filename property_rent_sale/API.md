# Property Rent & Sale: Mobile API (v1)

Base URL: `https://YOUR-DOMAIN/api/v1` (set **Settings > Technical > Web base URL** to your public domain, because image URLs are built from it).

All requests and responses are JSON. Send `Content-Type: application/json` with bodies.

## Authentication (tokens with refresh)

| Token | Lifetime | Use |
|---|---|---|
| `access_token` | 1 hour (`expires_in` = 3600) | `Authorization: Bearer <access_token>` on protected calls |
| `refresh_token` | 30 days (`refresh_expires_in`) | Only for `POST /auth/refresh` |

Flow:
1. `POST /auth/login` with `login`, `password` and an optional `device` name. Store both tokens securely (Keychain / Keystore).
2. Call protected endpoints with the access token.
3. When a call returns `401 invalid_token`, call `POST /auth/refresh` with the refresh token. **Save the new pair**: the old refresh token stops working immediately after it is used.
4. If refresh returns `401`, send the user to the login screen.
5. `POST /auth/logout` on sign-out. It closes the whole session.

Security behaviour:
- Tokens are stored hashed on the server. A stolen database does not reveal usable tokens.
- If an already-used refresh token is presented again, the server assumes theft and closes the whole session (`refresh_token_reused`). The user must log in again.
- Repeated wrong passwords trigger Odoo's login cooldown and return `401`.
- Two-factor (TOTP) accounts are not supported by this API yet.

## Errors

Every error uses the same shape:
```json
{"error": {"code": "validation_error", "message": "Please correct the highlighted fields.",
           "details": {"email": "A valid email is required."}}}
```

| HTTP | code | Meaning |
|---|---|---|
| 400 | `missing_fields`, `invalid_json` | Request is incomplete or malformed |
| 401 | `missing_token`, `invalid_token` | Access token missing, expired or revoked |
| 401 | `invalid_credentials` | Wrong login or password |
| 401 | `invalid_refresh_token`, `refresh_token_expired`, `refresh_token_reused` | Refresh failed; log in again |
| 403 | `forbidden` | Not allowed |
| 404 | `not_found` | Resource missing or not public / not yours |
| 422 | `validation_error` | Fields are invalid; see `details` |
| 500 | `server_error` | Unexpected; retry later |

## Endpoints

### Authentication
| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/auth/login` | `login`, `password`, `device?` | tokens + `user` |
| POST | `/auth/refresh` | `refresh_token` | new tokens |
| POST | `/auth/logout` | optional `refresh_token` (header access token also accepted) | `{ok: true}` |
| GET | `/auth/me` | auth | `{user}` |

### Public catalogue (no login)
| Method | Path | Notes |
|---|---|---|
| GET | `/home` | `welcome`, `counts`, `featured`, `latest`, `areas`, `types` |
| GET | `/properties` | Filters below, `page`, `limit` (1-50, default 20), `sort` |
| GET | `/properties/{id}` | Full detail: photos, amenities, agent, description |
| GET | `/property-types` | |
| GET | `/amenities` | |
| GET | `/districts` | Area names for filters |
| POST | `/inquiries` | Enquiry about a property (see below) |
| POST | `/listing-requests` | Owner asks to list a property |

Listing filters (query string): `usage` (`rent` | `sale`), `type_id`, `q`, `district`, `bedrooms` (min), `bathrooms` (min), `parking` (min), `furnished` (`furnished` | `semi` | `unfurnished`), `min_price`, `max_price` (rent or sale price, depending on `usage`), `area_min`, `area_max`, `amenity` (repeat for each feature; listings must have all of them), `sort` (`price_asc`, `price_desc`, `area_desc`, `area_asc`, `oldest`; default newest).

Example:
```
GET /api/v1/properties?usage=rent&district=Al%20Olaya&bedrooms=2&sort=price_asc&limit=10&page=1
```
Response:
```json
{"data": [{"id": 3, "name": "...", "purpose": "rent", "rent_price": 9500.0, "sale_price": null,
           "currency": "SAR", "cover_image": "https://.../web/image/property.property/3/image_1920",
           "district": "Al Olaya", "city": "Riyadh", "bedrooms": 4, "bathrooms": 3, "area": 260.0,
           "latitude": 24.695, "longitude": 46.682, "web_url": "https://.../properties/3", "...": "..."}],
 "meta": {"page": 1, "limit": 10, "total": 1, "pages": 1}}
```

Only published, active properties are returned. Leased (rented) properties are hidden from public search and return `404` on their detail.

Enquiry (`POST /inquiries`):
```json
{"property_id": 3, "name": "Omar", "email": "omar@example.com", "phone": "+966...",
 "intent": "rent", "preferred_date": "2026-12-05", "message": "Is it available?"}
```
`intent`: `rent`, `buy` or `info`. If the request carries a valid access token, the enquiry is linked to that user. Returns `201`.

### Tenant (login required)
| Method | Path | Notes |
|---|---|---|
| GET | `/me/leases` | Your lease contracts |
| GET | `/me/leases/{id}` | Lease with rent `schedule` (status, invoice number and payment state) |
| GET | `/me/maintenance` | Your maintenance requests |
| POST | `/me/maintenance` | `lease_id`, `subject`, `description?`, `priority?` (`0` low, `1` normal, `2` high, `3` urgent). Returns `201` |
| GET | `/me/favorites` | Your saved properties |
| PUT | `/me/favorites/{property_id}` | Save a property (idempotent). `201` when newly saved, `200` if already saved |
| DELETE | `/me/favorites/{property_id}` | Remove a saved property |

A tenant only sees their own leases and requests. Asking for someone else's lease returns `404`.

## Example session (curl)
```bash
# 1. Log in
curl -X POST $BASE/auth/login -H 'Content-Type: application/json' \
     -d '{"login":"tenant@example.com","password":"secret","device":"Pixel 8"}'

# 2. Protected call
curl $BASE/me/leases -H "Authorization: Bearer $ACCESS"

# 3. Refresh when the access token expires (save the NEW refresh_token)
curl -X POST $BASE/auth/refresh -H 'Content-Type: application/json' \
     -d "{\"refresh_token\":\"$REFRESH\"}"

# 4. Log out
curl -X POST $BASE/auth/logout -H "Authorization: Bearer $ACCESS"
```

## Notes for the app team
- **Images:** `cover_image` and `photos[].url` are absolute URLs; load them directly.
- **Money:** amounts are numbers in the listing currency (`currency`, e.g. `SAR`).
- **Dates:** ISO format (`YYYY-MM-DD`); timestamps are UTC.
- **CORS:** not enabled. Native apps are unaffected. Enable it if you also build a web client.
- **Logout everywhere / password change:** not automated yet; sessions end at refresh expiry or logout.
- Expired token records are removed daily by a scheduled job.
