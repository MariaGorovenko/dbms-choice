"""Sequential pgBackRest worker in a network-isolated container.

Only PostgreSQL's private Unix socket, read-only PGDATA, and the dedicated
encrypted repository are available. No Docker socket or arbitrary paths.
"""
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import uuid

REPO = Path("/var/lib/pgbackrest/repo")
LIVE_SOCKET = "/var/run/postgresql"
LABEL = re.compile(r"^[0-9]{8}-[0-9]{6}F(?:_[0-9]{8}-[0-9]{6}[ID])?$")
LOG = logging.getLogger("backup")
LOCK = (168421, 10)


class BackupError(RuntimeError):
    pass


def checked(args, timeout=600):
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, timeout=timeout, check=False)
    if result.returncode:
        # Never put credentials or raw subprocess diagnostics in API records.
        LOG.error("Command %s %s failed (exit %s): %s", args[0], args[-1], result.returncode,
                  result.stdout[-3000:].replace(os.environ.get("PGBACKREST_REPO1_CIPHER_PASS") or "\x00", "[REDACTED]").replace(os.environ.get("POSTGRES_PASSWORD") or "\x00", "[REDACTED]"))
        raise BackupError(f"{Path(args[0]).name} returned {result.returncode}")
    return result.stdout


def backrest(*args):
    return checked(["pgbackrest", "--stanza=dbms", *args])


def backup_info():
    return json.loads(backrest("--log-level-console=off", "--output=json", "info"))[0]["backup"]


def manifest(label):
    if not LABEL.fullmatch(label):
        raise BackupError("Unexpected backup label")
    return REPO / "backup" / "dbms" / label / "backup.manifest"


def digest_bytes(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify_manifest(label, expected):
    if digest_bytes(manifest(label)) != expected:
        raise BackupError("Manifest SHA-256 mismatch")


def corruption_test(label, expected):
    # Exercise the exact SHA-256 verifier on a PRIVATE copy, never corrupt repo.
    verify_manifest(label, expected)
    with tempfile.TemporaryDirectory(prefix="checksum-test-") as folder:
        copy = Path(folder) / "manifest"
        shutil.copyfile(manifest(label), copy)
        if digest_bytes(copy) != expected:
            raise BackupError("Original checksum was not reproduced")
        with copy.open("r+b") as stream:
            first = stream.read(1)
            if not first:
                raise BackupError("Empty manifest")
            stream.seek(0)
            stream.write(bytes([first[0] ^ 1]))
        return digest_bytes(copy) != expected


def verify_backup(label, expected):
    verify_manifest(label, expected)
    # Repository-wide verification works with PostgreSQL-16 compatible older
    # releases too. It checks referenced file/WAL checksums across the chain.
    output = backrest("--output=text", "verify")
    if re.search(r"status:\s*(?:error|invalid)|invalid files:\s*[1-9]", output, re.IGNORECASE):
        raise BackupError("Repository verification found invalid files")


def connect(socket=LIVE_SOCKET, port=5432):
    import psycopg2
    return psycopg2.connect(host=socket, port=port, dbname=os.environ["POSTGRES_DB"],
                            user=os.environ["POSTGRES_USER"], password=os.environ["POSTGRES_PASSWORD"],
                            connect_timeout=5)


def fingerprint(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT id::text,name,category,license_type,is_active FROM dbms ORDER BY id")
        rows = cur.fetchall()
    return {"catalog_count": len(rows), "catalog_sha256": hashlib.sha256(
        json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()}


def restore_args(path, label):
    if not LABEL.fullmatch(label) or path.parent == Path("/var/lib/postgresql") or not str(path).startswith("/tmp/dbms-restore-"):
        raise BackupError("Unsafe restore destination")
    return [f"--pg1-path={path}", f"--set={label}", "--type=immediate", "--target-action=promote",
            f"--tablespace-map-all={path.parent / 'tablespaces'}", "restore"]


def restore_test(row):
    verify_backup(row["storage_path"], row["checksum"])
    folder = Path(tempfile.mkdtemp(prefix="dbms-restore-", dir="/tmp"))
    data = folder / "pgdata"
    socket = folder / "socket"
    data.mkdir(mode=0o700)
    socket.mkdir(mode=0o700)
    (folder / "tablespaces").mkdir(mode=0o700)
    safe_cleanup = True
    try:
        backrest(*restore_args(data, row["storage_path"]))
        opts = f"-c listen_addresses='' -c unix_socket_directories={socket} -c port=55432 -c archive_mode=off"
        checked(["pg_ctl", "-D", str(data), "-l", str(folder / "postgres.log"),
                 "-o", opts, "-w", "-t", "120", "start"], timeout=180)
        deadline = time.monotonic() + 120
        while True:
            try:
                restored = connect(str(socket), 55432)
            except Exception:
                if time.monotonic() > deadline:
                    raise BackupError("Recovered database is unavailable") from None
                time.sleep(2)
                continue
            try:
                with restored.cursor() as cur:
                    cur.execute("SELECT pg_is_in_recovery()")
                    recovery = cur.fetchone()[0]
                    if not recovery:
                        cur.execute("SELECT id::text, backup_type FROM backup_records WHERE id=%s", (str(row["id"]),))
                        marker = cur.fetchone()
                        actual = fingerprint(restored)
                        expected = row["details"]["original_catalog"]
                        if marker != (str(row["id"]), row["backup_type"]) or actual != expected:
                            raise BackupError("Restored records do not match the original marker/catalog")
                        return {"marker_restored": True, "catalog_matches": True, **actual}
            finally:
                restored.close()
            if time.monotonic() > deadline:
                raise BackupError("Recovery did not finish in time")
            time.sleep(2)
    finally:
        if (data / "postmaster.pid").exists():
            try:
                checked(["pg_ctl", "-D", str(data), "-m", "fast", "-w", "-t", "60", "stop"], timeout=90)
            except Exception:
                safe_cleanup = False
                LOG.error("Isolated restore could not be stopped; private directory retained")
        if safe_cleanup:
            shutil.rmtree(folder)
        else:
            raise BackupError("Isolated restore cleanup failed")


def audit(cur, row, action, detail):
    cur.execute("""INSERT INTO audit_logs(id,user_id,action,entity_type,entity_id,new_values)
                   VALUES (%s,%s,%s,'backup_records',%s,%s::jsonb)""",
                (str(uuid.uuid4()), str(row["requested_by"]) if row["requested_by"] else None,
                 action, str(row["id"]), json.dumps(detail)))


def claim(conn):
    from psycopg2.extras import RealDictCursor
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""SELECT * FROM backup_records WHERE status='QUEUED'
                       ORDER BY created_at,id LIMIT 1 FOR UPDATE SKIP LOCKED""")
        row = cur.fetchone()
        if row:
            cur.execute("UPDATE backup_records SET status='RUNNING' WHERE id=%s", (str(row["id"]),))
            audit(cur, row, "BACKUP_STARTED", {"operation": row["pending_action"]})
    conn.commit()
    return row


def perform(conn, row):
    action = row["pending_action"]
    details = dict(row["details"] or {})
    details.pop("last_error", None)
    details.pop("failed_operation", None)
    fields = {}
    if action == "BACKUP":
        details["original_catalog"] = fingerprint(conn)
        # Ensure committed marker and catalog data before physical backup starts.
        conn.commit()
        previous = {entry["label"] for entry in backup_info()}
        backrest("--type=" + ("full" if row["backup_type"] == "FULL" else "incr"), "backup")
        new = [entry for entry in backup_info() if entry["label"] not in previous]
        if len(new) != 1 or new[0]["type"] != ("full" if row["backup_type"] == "FULL" else "incr"):
            raise BackupError("Requested backup type was not actually produced")
        item = new[0]
        label = item["label"]
        sha = digest_bytes(manifest(label))
        prior = item.get("prior")
        parent = None
        if prior:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM backup_records WHERE storage_path=%s AND checksum<>''", (prior,))
                found = cur.fetchone()
                if found is None:
                    raise BackupError("Incremental parent is not registered")
                parent = found[0]
        elif row["backup_type"] == "INCREMENTAL":
            raise BackupError("Incremental backup has no predecessor")
        fields.update(storage_path=label, checksum=sha, parent_backup_id=parent,
                      size_bytes=int(item["info"]["repository"]["delta"]))
        details.update({"encrypted":True, "cipher":"aes-256-cbc", "manifest_sha256":sha,
                        "repository_bytes":int(item["info"]["repository"]["size"]),
                        "database_bytes":int(item["info"]["size"]), "prior":prior})
        # Record metadata before verification so a failed checksum can be investigated.
        with conn.cursor() as cur:
            cur.execute("""UPDATE backup_records SET storage_path=%s,checksum=%s,parent_backup_id=%s,
                           size_bytes=%s,details=%s::jsonb WHERE id=%s""",
                        (label, sha, parent, fields["size_bytes"], json.dumps(details), str(row["id"])))
        conn.commit()
        verify_backup(label, sha)
        fields["verified"] = True
        details["verification"] = "PASS"
    elif action == "VERIFY":
        verify_backup(row["storage_path"], row["checksum"])
        fields["verified"] = True
        details["verification"] = "PASS"
    elif action == "CORRUPTION_TEST":
        if not corruption_test(row["storage_path"], row["checksum"]):
            raise BackupError("Corruption was not detected")
        details["corruption_detected"] = True
    elif action == "RESTORE":
        details["restore"] = restore_test(row)
        fields["restored"] = True
    else:
        raise BackupError("Unknown operation")
    with conn.cursor() as cur:
        cur.execute("""UPDATE backup_records SET status='AVAILABLE',pending_action=NULL,details=%s::jsonb,
                       verified_at=CASE WHEN %s THEN now() ELSE verified_at END,
                       restored_at=CASE WHEN %s THEN now() ELSE restored_at END WHERE id=%s""",
                    (json.dumps(details), bool(fields.get("verified")), bool(fields.get("restored")), str(row["id"])))
        audit(cur, row, "BACKUP_COMPLETED", {"operation":action, "result":"PASS"})
    conn.commit()


def fail(conn, row, error):
    conn.rollback()
    action = row["pending_action"]
    message = str(error) if isinstance(error, BackupError) else type(error).__name__
    LOG.error("%s failed: %s", action, message)
    with conn.cursor() as cur:
        cur.execute("""UPDATE backup_records SET status='FAILED',pending_action=NULL,
                       details=details || %s::jsonb WHERE id=%s""",
                    (json.dumps({"last_error":message,"failed_operation":action}),str(row["id"])))
        audit(cur, row, "BACKUP_FAILED", {"operation":action,"result":message})
    conn.commit()


def main():
    logging.basicConfig(level=logging.INFO)
    while True:
        conn = None
        try:
            conn = connect()
            with conn.cursor() as cur:
                cur.execute("SELECT pg_try_advisory_lock(%s,%s)", LOCK)
                if not cur.fetchone()[0]:
                    raise BackupError("Another backup worker is active")
                # A restarted worker never silently repeats an interrupted job.
                cur.execute("""UPDATE backup_records SET status='FAILED',pending_action=NULL,
                               details=details || '{"last_error":"Worker interrupted"}'::jsonb
                               WHERE status='RUNNING'""")
            conn.commit()
            LOG.info("BACKUP_WORKER_READY")
            while True:
                row = claim(conn)
                if row:
                    try:
                        perform(conn, row)
                    except Exception as exc:
                        fail(conn, row, exc)
                else:
                    time.sleep(2)
        except Exception as exc:
            LOG.warning("Backup worker waiting: %s", type(exc).__name__)
            time.sleep(5)
        finally:
            if conn is not None:
                conn.close()


if __name__ == "__main__":
    main()
