#!/bin/sh
set -eu
if [ -z "${PGBACKREST_REPO1_CIPHER_PASS:-}" ]; then
    echo "Backup encryption key missing; run scripts/prepare_backup.sh first" >&2
    exit 1
fi
# Only initialize the new dedicated repository volume. Never chown PGDATA.
for dir in /var/lib/pgbackrest /var/lib/pgbackrest/repo /var/lib/pgbackrest/lock /var/lib/pgbackrest/log /var/lib/pgbackrest/spool; do
    mkdir -p "$dir"
    chown postgres:postgres "$dir"
    chmod 700 "$dir"
done

if [ "${1:-}" = "backup-worker" ]; then
    shift
    # Official PostgreSQL 16 Alpine uses gosu or su-exec depending on the image.
    if command -v gosu >/dev/null 2>&1; then
        exec gosu postgres "$@"
    fi
    exec su-exec postgres "$@"
fi

# Preserve the official entrypoint and all existing initialization behavior.
exec docker-entrypoint.sh "$@"
