#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 --username postgres --dbname postgres --set=pass="$FLEET_DB_PASSWORD" <<'SQL'
CREATE ROLE fleet LOGIN PASSWORD :'pass' NOSUPERUSER NOCREATEROLE NOCREATEDB;
CREATE DATABASE fleet OWNER fleet;
REVOKE ALL ON DATABASE fleet FROM PUBLIC;
SQL
