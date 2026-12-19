# The preparation script passes the exact digest of the running PostgreSQL image.
ARG POSTGRES_BASE=postgres:16-alpine
FROM ${POSTGRES_BASE}
USER root
RUN apk add --no-cache pgbackrest python3 py3-psycopg2 \
    && /usr/local/bin/postgres --version | grep -q ' 16\.' \
    && pgbackrest version \
    && pgbackrest help verify >/dev/null \
    && python3 -c 'import psycopg2'
COPY pgbackrest.conf /etc/pgbackrest/pgbackrest.conf
COPY entrypoint.sh /usr/local/bin/dbms-backup-entrypoint
RUN chmod 755 /usr/local/bin/dbms-backup-entrypoint \
    && chmod 644 /etc/pgbackrest/pgbackrest.conf
ENTRYPOINT ["/usr/local/bin/dbms-backup-entrypoint"]
CMD ["postgres"]
