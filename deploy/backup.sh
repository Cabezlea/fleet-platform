#!/bin/sh
set -eu
umask 077
file="/backups/fleet-$(date -u +%Y%m%d-%H%M%S)-$$.dump"
trap 'rm -f "$file.tmp"' EXIT
pg_dump --no-owner --no-privileges -Fc -f "$file.tmp"
pg_restore --list "$file.tmp" >/dev/null
mv "$file.tmp" "$file"
echo "Created $file"
find /backups -name 'fleet-*.dump' -type f -mtime +14 -delete
