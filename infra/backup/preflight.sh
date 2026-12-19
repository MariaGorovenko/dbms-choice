#!/bin/sh
# A separate, network-isolated service sharing only the database Unix socket,
# read-only PGDATA and the private backup repository.
set -eu
until pgbackrest --stanza=dbms stanza-create && pgbackrest --stanza=dbms check; do
    echo "pgBackRest preflight not ready; retrying in 10 seconds" >&2
    sleep 10
done
echo "PGBACKREST_PREFLIGHT_PASS: stanza and WAL archive checked"
# No automatic backups, restores or expiry in infrastructure stage 07a.
while :; do sleep 60; done
