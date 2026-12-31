# Fleet Platform · Operating the PostgreSQL release

## First launch on the existing Mac

Start Docker Desktop with Compose v2 and stop the old Django server with Control-C. Run these commands from the project root, beside manage.py. Only Python 3, Git and Docker are required on the host. Node, Django and the geometry engine are installed in the images.

```sh
docker compose version
./fleet import-local
./fleet status
```

Open [the workspace](http://127.0.0.1:8010/app/) and sign in with your existing staff account. The administration site remains at the domain root. Customers use /portal/login/ with dedicated non-staff accounts. Keep the production company's information separate from development data and confirm that you have commercial rights to all CAD inputs.

The one-time import reads ~/.fleet-platform/purchasing.sqlite3 or the purchasing.sqlite3 file in FLEET_DATA_DIR. It creates a consistent snapshot, checks integrity, migrates the copy and loads an empty PostgreSQL database in a transaction. It compares copied row counts before commit. Django permissions are rebuilt, user assignments are retained and sessions expire. Old command-line data/fleet.sqlite3 is a separate store and is excluded. No example data is inserted.

Before resuming entries, compare your customers, open orders, invoice balances, most recent receipts and at least one stored STEP file. Keep the original read-only. Opening the old Python server separately can split changes between databases. If import fails after data loaded, use ./fleet status and ./fleet logs, then ./fleet up after resolving the problem. The importer refuses to overwrite populated tables. Large CAD archives can exceed container memory or the 1 GiB temporary volume. Size the temporary volume and available memory before that migration.

## Daily commands

| Command | Effect |
| --- | --- |
| `./fleet up` | Build the pinned frontend, use PostgreSQL, back up an existing schema before migration, start services |
| `./fleet status` | Check service health |
| `./fleet logs` | Read recent service output |
| `./fleet backup` | Create another database dump |
| `./fleet stop` | Stop services and preserve volumes |
| `./fleet admin` | Create an administrator for an empty install |

Keep the per-company settings in ~/.fleet-platform/companies/south/.env private and preserve them across upgrades. Do not commit credentials, dumps or customer files. Never use compose down -v on a company you intend to keep. A clean install uses ./fleet up followed by ./fleet admin. Avoid creating users in an empty target before a planned import.

## Application structure and access

The browser runs React and TypeScript from frontend/. Django serves the compiled files and authenticates same-origin requests with session cookies and CSRF tokens. The form drawer renders metadata from backend/console/forms_api.py. Django revalidates every submission. API endpoints enforce staff status and the relevant permission. Use Administration → Groups for roles. Check the linked Django screens separately when creating restricted roles.

| Responsibility | Access |
| --- | --- |
| Intake, estimates, decisions, job costs and completion | supply.operate_service |
| Locations, catalog, purchases, receipts, counts and job stock | supply.operate_supply |
| Invoices, receipts, credits, refunds and reversals | supply.operate_billing |
| Margin, customer reports and CSV | supply.view_performance |
| Engineering | Service access plus purchasing permissions for drawings, materials, bodies, fabrication estimates and cost lines |
| Customer decisions | Dedicated non-staff login linked through Portal access to one customer |

A dispatcher who also issues parts needs service and supply. Restrict billing and administration separately. Keep a second administrator for recovery. Avoid assigning superuser status to daily staff.

The Engineering screen accepts trusted STEP uploads. The CAD worker runs on a private network without database credentials. Assign every body a sourced material, check its dimensions, create a batch on an open job and review its bid. Net mass equals volume in mm³ times density in kg/m³ divided by one billion. Purchased stock also depends on blanks, cut allowances, yield, minimum quantities and freight. Use quoted stock when those drive the cost. Net-mass pricing uses verified purchase weights and rejects duplicate stock lines. Geometry alone does not determine a safe load or certify a repair.

Stock is valued by receipt lot. Quote rates and job costs come from your inputs. Issue a part from inventory once to post the cost. Avoid entering it again as a manual charge. Revised scope requires fresh approval. The dashboard compares posted cost against the latest estimated cost for open jobs. Gross profit in Performance uses net sales before tax less costs posted to nonvoid invoices. The date range and aging reports remain available in Django.

## Company isolation

Each company gets a Compose project, access credentials, PostgreSQL cluster, application, CAD worker, network and backup directory. There is no request parameter for switching tenants. Host administrators retain access to all instances on a shared host. Use separate hosts or equivalent isolation for unrelated paying customers.

For a new company, set COMPANY to a unique lowercase slug, SHOP_NAME to its display name and FLEET_PORT to a free local port. Export these variables in the shell for every command for that company. Run ./fleet up and ./fleet admin. Never use import-local for another company. The default slug south is reserved for the existing install. A separate host per public domain is assumed.

## Backups and disaster recovery

The backup service runs a custom-format pg_dump on startup and every six hours while running. It checks the archive directory with pg_restore --list before renaming the file. Dumps older than 14 full days are pruned on subsequent successful runs. The health check looks for a dump within seven hours. These dumps include CAD data, customer details and password hashes. They are local and unencrypted by this application. Encrypt the disk, replicate dumps to restricted off-host storage and alert on stale backups. A backup on a sleeping laptop cannot meet an always-on schedule.

Rehearse restoration on a trusted recovery host. Put a known-good dump in a protected directory, set the absolute path in DUMP and choose an unused COMPANY and port. The destination must have no tables. The restore command starts locally, uses a single transaction and checks key table counts. Do not send journal entries from a recovery copy.

```sh
export COMPANY=recovery SHOP_NAME='Isolated recovery' FLEET_PORT=8020
./fleet restore-new "$DUMP"
./fleet status
```

Verify the counts, open a drawing, reconcile receipts and balances and confirm login before any cutover. Stop the recovered stack when the rehearsal is over. A rollback to the original SQLite snapshot loses any later PostgreSQL writes unless reconciled first.

## Public host

Install Docker with Compose on a maintained host. Restore there privately first. Point a dedicated DNS name to it. Limit inbound access to 80 and 443 plus restricted administrator access. Put only the fully qualified hostname in the file named domain beside the company's .env. Run ./fleet up. This selects the public overlay, disables debug and local port publishing, sets secure cookies and HTTPS redirects, and fronts Gunicorn with Caddy. Caddy needs working DNS and access to obtain certificates. Only expose the proxy. Check certificate issuance, HTTP redirects, staff authentication, customer boundaries, backup restoration, upload limits, logs and /app/health/ before accepting traffic. Keep independent security review, monitoring, dependency updates and load testing in the release process. The current dashboard fetches the authorized workspace together and paginates in the browser. Measure larger datasets before onboarding a high-volume shop.

## Billing and QuickBooks Online

A credit reduces open sales or tax. A refund records money already returned elsewhere and requires a matching credit against a payment. A reversal corrects a payment and reopens the balance. No payment processor is connected. To replace an incorrect invoice, reconcile its payments, void the invoice and use Reissue. The original stays in the audit trail. The replacement has a new number and cannot exceed the closed job's amount before tax.

New invoices, payments and corrections create balanced journal rows in the same transaction. Imported historical activity is excluded from export. Reconcile opening balances before exporting later receipts against historical invoices. This is a one-way general-ledger export. It does not create native QuickBooks invoices, collect payments, calculate tax, reconcile bank feeds or synchronize inventory.

Configure a dedicated QuickBooks company and account mapping with your bookkeeper. Create a private books.env beside the company's .env with one KEY=value per line and permissions 600. Set QBO_MODE to sandbox or production, QBO_REALM to the company ID, QBO_ACCESS_TOKEN to a valid OAuth access token, and QBO_CLEARING, QBO_SALES, QBO_TAX and QBO_CASH to distinct account IDs. Use a clearing account compatible with general journal entries. Refresh the token externally. Use an isolated noncommercial dataset for sandbox trials. The first send binds the journal history to that environment and realm.

Run ./fleet books for a read-only preview. Inspect the amounts, accounts, dates and destination. Only after approval, run ./fleet books --send followed by the company ID and optionally --limit 1. Each send can affect external books. The Accounting screen shows status and identifiers. If an outcome is unknown, reconcile the entry UUID in QuickBooks. Only retry a confirmed missing journal using --retry followed by its local journal ID with --send. Preserve the original request ID. If it already posted remotely, reconcile its remote ID before enabling additional exports. Do not retry blindly.
