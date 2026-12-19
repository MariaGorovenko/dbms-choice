#!/bin/sh
# Creates and checks a PRIVATE logical safety dump, then builds the custom
# image. Does not recreate, stop or restore the running PostgreSQL container.
set -eu
cd "$(dirname "$0")/.."
umask 077

test -f .env
chmod 600 .env
# Never print or commit the key. Retain the same key for all future restores.
if ! grep -q '^BACKUP_CIPHER_PASS=' .env; then
    key=$(openssl rand -hex 32)
    printf '\nBACKUP_CIPHER_PASS=%s\n' "$key" >> .env
    unset key
fi
if ! grep -Eq '^BACKUP_CIPHER_PASS=[0-9a-fA-F]{64}$' .env; then
    echo "Invalid backup key in .env; keep the existing key, check format." >&2
    exit 1
fi
docker compose config --quiet
container=$(docker compose ps -q db)
if [ -z "$container" ]; then
    echo "The existing database container must be running." >&2
    exit 1
fi
original_image=$(docker inspect --format '{{.Image}}' "$container")
original_name=$(docker inspect --format '{{.Config.Image}}' "$container")
if [ "$original_name" = "dbms-choice-pgbackrest:local" ]; then
    echo "The new PostgreSQL image is already running; preparation is not needed." >&2
    exit 1
fi
base=$(docker image inspect --format '{{if .RepoDigests}}{{index .RepoDigests 0}}{{end}}' "$original_image")
if [ -z "$base" ]; then
    # Fallback for a locally tagged source image; the version/UID checks
    # below are still mandatory.
    base=dbms-choice-pg16-base:local
    docker image tag "$original_image" "$base"
fi
original_version=$(docker compose exec -T db postgres --version | tr -d '\r')
original_uid=$(docker compose exec -T db id -u postgres | tr -d '\r')
case "$original_version" in
    *" 16."*) ;;
    *) echo "Unexpected PostgreSQL version; refusing to continue." >&2; exit 1 ;;
esac
volume=$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{.Name}}{{end}}{{end}}' "$container")
if [ -z "$volume" ]; then
    echo "Could not confirm the existing named PostgreSQL volume." >&2
    exit 1
fi

parent="$HOME/dbms-choice-backups"
mkdir -p "$parent"
chmod 700 "$parent"
directory=$(mktemp -d "$parent/pre-pgbackrest.XXXXXXXX")
dump="$directory/dbms-choice.dump"
echo "Creating safety dump in $directory"
docker compose exec -T db sh -ec 'exec pg_dump -Fc --no-password -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$dump"
test -s "$dump"
# Read the entire dump through pg_restore without connecting or executing SQL.
docker compose exec -T db pg_restore --exit-on-error --file=/dev/null < "$dump"
(cd "$directory" && shasum -a 256 dbms-choice.dump > dbms-choice.dump.sha256 && shasum -a 256 -c dbms-choice.dump.sha256)
printf 'image_id=%s\nimage_ref=%s\nversion=%s\npostgres_uid=%s\nvolume=%s\n' \
    "$original_image" "$base" "$original_version" "$original_uid" "$volume" > "$directory/source.txt"
# Preserve the exact previous image for a possible rollback.
docker image tag "$original_image" dbms-choice-postgres16-rollback:local

echo "Building from $base (existing PostgreSQL data is not mounted)"
docker build --pull=false --build-arg "POSTGRES_BASE=$base" -t dbms-choice-pgbackrest:local infra/backup
new_version=$(docker run --rm --entrypoint postgres dbms-choice-pgbackrest:local --version)
new_uid=$(docker run --rm --entrypoint id dbms-choice-pgbackrest:local -u postgres)
test "$new_version" = "$original_version"
test "$new_uid" = "$original_uid"
docker run --rm --entrypoint sh dbms-choice-pgbackrest:local -ec 'pgbackrest version; python3 -c "import psycopg2"'
echo "PREPARATION_PASS: verified safety dump, identical PostgreSQL version and UID"
echo "Database still running unchanged. Original volume: $volume"
echo "Safety dump: $dump"
