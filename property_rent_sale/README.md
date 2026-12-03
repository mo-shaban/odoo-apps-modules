# Property Rent & Sale (Odoo 20)

Replaces `property_management_ee` and `property_rental_mgt_app`, which were Odoo 15 code.
This module depends only on Odoo 20 Community apps (account, mail, website, portal).
It does NOT depend on `account_asset`, which is Enterprise-only in Odoo 20.

## Install
1. Copy the `property_rent_sale` folder into an addons path.
2. Apps > Update Apps List, then install "Property Rent & Sale".
3. Make sure a chart of accounts is installed (Accounting), so invoices can be posted.
4. Set an income account on the "Property Rent" and "Property Sale" products, and a
   receivable account on each tenant/buyer partner.

## What it does
- Properties: type, rent / sale / both, address, specs, amenities, photo, owner, manager.
- Lease contracts: schedule generated on start (monthly, quarterly or yearly billing,
  prorated last period), overlap protection, termination, renewal, expiry cron,
  renewal reminder activities, PDF contract report.
- Rent invoicing: cron creates a draft invoice for each due schedule line.
- Sales: reserve, down payment invoice plus balance invoice, mark sold only when fully paid,
  cancellation releases the property.
- Maintenance requests with priority, vendor, cost and lifecycle.
- Broker / salesperson commission on leases and sales.
- Website: /properties (search and filters), /properties/<id> detail page, enquiry form
  that creates an Enquiry in the backend.
- Tenant portal: /my/leases (own leases and rent schedule), raise maintenance requests,
  /my/maintenance.

## Not yet covered (candidates for a second module)
Multi-unit buildings with floors and rooms, utility meters and readings, insurance and
safety certificates with expiry alerts, late-payment fines, termination penalties, owner
commission worksheets and payouts, offers/negotiation workflow, several photos and
document attachments per property, and the income, occupancy, GFA and per-location reports.

## Website: pages, links, footer and colours
Configure everything under Property > Configuration > Website:
- **Website Settings**: brand name, tagline, footer description, copyright text, phone, email,
  address, WhatsApp, social media URLs, and all colours (primary, accent, sale, hero dark,
  header and footer). Colours are checked to be hex values like #1f4fd8 and apply to every page.
- **Navigation & Footer Links**: links in the header menu (kept in sync with the site menu)
  and the Explore, Company and Legal footer columns. Reorder, hide or add links at any time.
- **Website Pages**: content pages such as About us, Contact, Privacy policy and Terms.
  Each page is served at /p/<address>. Tick "Show contact details" to add the contact card.
Starter content is created on install and on upgrade, and only when none exists yet.

## Rent and buy requests create records
When a visitor clicks "Rent this property" or "Buy this property" on the website, or sends the
same request from the mobile app:
- A **draft lease** (rent) or **draft sale** (buy) is created for the property, with the visitor
  saved as a contact (matched by email when possible).
- The property shows the new lease or sale and the request count, and a review task is assigned to
  the property manager.
- The property status does **not** change yet. Staff start the lease (property becomes Rented) or
  reserve the sale (property becomes Reserved) after checking the request.
Requests entered by staff in the backend do not create drafts automatically.

## Visual design (Nova Estates theme)
- Palette: navy `#142C3D` (primary), champagne gold `#C5A46D` (accent), ivory and white surfaces,
  and success, warning and error colours. Change them under Property > Configuration > Website >
  Website Settings; they apply to every page.
- Typography: Inter (English) and IBM Plex Sans Arabic / Cairo (Arabic), loaded from Google Fonts.
  On a server without internet access the browser falls back to the system font.
- Right-to-left layout is automatic for Arabic.
- Logo: upload the company logo under Settings > Companies (Odoo shows it in the header).

## Backend: simple navigation and dashboard
- Sidebar (Property menu): Dashboard, Properties, Leases, Sales, Maintenance, Requests
  (Enquiries and Listing requests) and Settings (property types, amenities and the website
  settings, pages and links). Rarely used screens sit under Settings.
- Dashboard: four figures (occupancy rate, monthly rent, outstanding rent, open maintenance), rent
  due and collected for the last 12 months, occupancy split, the six newest properties, and the
  eight most recent activity items. It reads live data and only opens for internal property users.
- Each form shows one primary button for its current state. Cancel and terminate are plain text
  links that ask for confirmation.
- New leases start today and run for 12 months by default.

## Mobile API
See `API.md` for the full endpoint list, token refresh flow and error codes. Base path: `/api/v1`.

## Public website (property portal)
- Home page (`/`): search bar (rent / buy, location, type, beds), categories with counts,
  featured properties, popular areas, latest listings, agents, and a "List your property" call to action.
- Listing (`/properties`): sidebar filters (purpose, type, area, price, area size, bedrooms,
  bathrooms, furnishing, parking, features that must all match), sorting, grid and list views,
  a map of the first result, favourites, and pagination.
- Property page (`/properties/<slug>`): photo gallery with thumbnails, key facts, description,
  features, location map, mortgage calculator (for sale), listing agent with call and email,
  request form (rent / buy / info with a preferred viewing date), and similar listings.
- List your property (`/list-your-property`): owners submit a request, which appears under
  Operations > Listing Requests.
- Maps use OpenStreetMap embeds and need internet access in the visitor's browser.
- Favourites are stored in the visitor's browser only.

## Public website (earlier notes)
- The property listing is the website home page (`/`). A post-install hook sets the home
  page to `/properties` on new installs. To change it, use Website > Configuration > Settings
  (Homepage) or the website's Homepage URL field.
- `/properties` (also the "Properties" menu item): hero with All / For rent / For sale tabs,
  search, filters (type, beds, price range), sorting, and paginated cards.
- `/properties/<slug>`: gallery, specs, amenities, similar properties, and a sticky panel with
  "Rent this property", "Buy this property" and "Book a viewing". The request form captures
  rent / buy / info and a preferred viewing date, and creates a lead in Enquiries.
- Arabic and other languages: enable the language on the website (Website > Configuration >
  Languages). Interface text is translated; property names and descriptions are translated
  per record in Odoo.
- Demo property images are generated placeholders. Replace them with real photos.

## Translations
- `i18n/property_rent_sale.pot` is the template with every translatable string.
- `i18n/ar_001.po` is the complete Arabic translation (365 strings, right-to-left layout).
- To add a language, copy the template to `i18n/<code>.po` (for example `fr.po`, `es.po`),
  translate the `msgstr` lines, then run: `odoo-bin i18n loadlang -d <db> -l <code>` and
  update the module. Translators can also work in Odoo under Settings > Translations.
- After changing strings in code or views, regenerate the template with
  `odoo-bin i18n export -d <db> property_rent_sale`.

## Tests
`odoo -d <db> -u property_rent_sale --test-enable --test-tags /property_rent_sale`
