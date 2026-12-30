# Fleet Platform • service, inventory and collections

This release extends the existing Django and SQLite installation. Run the development server on loopback. Use only trusted CAD files. The development server, database and customer access flow have not been hardened for public use.

## Install and maintain

From the repository root with your virtual environment active, stop the server and back up the Django database before migrating. The default is ~/.fleet-platform/purchasing.sqlite3. FLEET_DATA_DIR overrides its parent directory. The earlier CLI database in data/fleet.sqlite3 is separate. Never commit databases, drawings, invoice data, customer records or keys.

Run python manage.py migrate, python manage.py check and python manage.py test backend.supply. Tests use a temporary database. Start with python manage.py runserver. The printed shop name defaults to South Trailers LLC and can be set through FLEET_SHOP_NAME. To roll back before any new real activity, stop the server and restore both the prior source revision and that backup. Reverting the supply migration drops its records.

## Set up once

1. Use /stock/ to add a location for each physical inventory point. Create one SKU per specification, form and unit. A sheet and a pound of the same material must be distinct SKUs. No automatic unit substitution occurs.
2. Link the material at item creation when the receipt should also supply CAD price history. Create the material with a sourced density in administration first.
3. For stock already held, enter an opening balance per item, location and lot. Use a unique count document and line. Do not receive the same stock twice. Prior purchases are never converted to on-hand quantities automatically.
4. Use /buy/ to add suppliers, then quotes. One line per SKU. Compare like quantities, finishes, freight terms and expiry dates. Select multiple matching vendor lines to place a PO. Use Print to save a PDF locally. Nothing is transmitted.
5. Receive against a PO line. Record actual delivery quantity, document number and line, cost and freight for this delivery only. Each split requires a distinct invoice line. Use the supplier's actual total mass for non-weight material units if known. Leave it empty rather than infer from geometry. A material-linked receipt creates its Purchase automatically. Do not enter it again under Purchases.

## Daily use

- /ops/ opens the job. Choose its Inventory link, or select the job on /stock/ and press Apply. Reserve from a specific lot. Only free units can transfer between locations. Issue after the current revision is approved and started. Issues consume this job's reservations first, then available units. No issue can consume another job's reservation.
- Issuing posts the part automatically. Use manual part charges only for non-stock purchases. A job return must use the original issue and original location before closeout. Transfer afterwards if needed. Release unused reservations before completion or cancellation.
- A physical count applies to one location and lot. It cannot go below held quantity. A vendor return moves stock out and requires a reference. Record financial credits separately. Receipt history and previous estimates remain historical.
- /stock/ledger/ traces movements. Landed unit cost equals (invoice amount + allocated freight) / received quantity rounded to four decimals. Stock value and posted amounts use cents. Very small rounding differences from invoice totals are possible. No FIFO assumption is made. Choose the actual lot.
- /review/ links a drawing-based estimate to a work order. A revised scope requires new approval. The service desk retains historical charges. Revised costs should cover the whole scope, not just the change.
- /billing/ shows jobs closed in the Service Desk with invoice references. Post one invoice per closeout. Confirm your tax amount and payment terms first. A payment entry records money received externally. Use a unique payment reference on each invoice, never payment credentials. This release has no refund or void flow. Verify data before submitting.
- /performance/ filters by invoice issue date. Weighted margin equals total pretax sales less recorded costs divided by total pretax sales. The open balance includes tax minus recorded payments through today. Aging begins after the due date. Cost variance is final posted cost minus the last estimate. Positive means over budget. These are operational results, not a general ledger.

## Access

The existing superuser has access to every page. For internal Django users, enable staff status and assign the minimum custom permissions under Supply / submission, directly or via groups. Supply.operate_service controls service orders and bid reviews, operate_supply controls stock and procurement, operate_billing controls invoices and payments, view_performance controls reports. Additional administration permissions are separate. Standard staff access alone does not grant these actions.

For customer approvals, use a separate, active Django user without staff status, superuser status or permissions. As superuser create one Customer portal access record under Supply. Select the correct customer. In a separate private browser sign in at /portal/login/. The account sees open, unexpired proposals for the entire linked customer. It can approve or decline the complete scope. Use the staff workflow for revisions. The response is an authenticated application record, not a digital signature service. Disable access to revoke it. No automatic external invites are sent.

## Operating boundaries

Single company and currency (USD), local deployment, one quoted quantity per PO line, invoice-backed receipts, explicit lots and a manually entered tax amount. No automatic carrier, payment processor, accounting or bank integration. Keep independent backups and reconcile externally. Production requires deployment configuration, separate environments, tested backups, access and concurrency review, scalability work, and stronger isolation for CAD ingestion.
