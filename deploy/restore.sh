#!/bin/sh
# Run only inside the destination database container, with a trusted dump on stdin.
set -eu
export PGUSER=fleet PGDATABASE=fleet
present=$(psql -XAt -v ON_ERROR_STOP=1 -c "SELECT count(*) FROM pg_tables WHERE schemaname='public'")
if [ "$present" != 0 ]; then
  echo "Restore aborted. The destination already contains tables." >&2
  exit 1
fi
pg_restore --single-transaction --exit-on-error --no-owner --no-privileges -d fleet
psql -X -v ON_ERROR_STOP=1 -c 'SELECT count(*) AS work_orders FROM fleet_workorder' \
  -c 'SELECT count(*) AS invoices FROM supply_invoice' \
  -c 'SELECT count(*) AS drawings FROM purchasing_drawing'
