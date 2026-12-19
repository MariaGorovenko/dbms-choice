"""Real browser backup/restore demonstration; never restores onto the live DB."""
import argparse
import getpass
import json
import subprocess
from pathlib import Path
import time
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright
from e2e import checked, login_ui


def verify_encryption(labels):
    """Read-only positive/negative/positive controls; never change the real key."""
    # repo-get decrypts the specified repository file using pgBackRest itself.
    # All plaintext (including the inner repository subkey) stays in this child.
    code = """
import os, secrets, subprocess, sys
from pathlib import Path

labels = {label.encode("ascii") for label in sys.argv[1:]}
relative_path = "backup/dbms/backup.info"
file_path = Path("/var/lib/pgbackrest/repo") / relative_path
cmd = ["pgbackrest", "--stanza=dbms", "--repo=1", "--log-level-console=off",
       "--log-level-stderr=error", "repo-get", relative_path]

def fail(stage, reason):
    print("ENCRYPTION_CHECK_FAIL:", stage, reason, flush=True)
    sys.exit(1)

def read_file(env):
    # Binary mode: wrong-key output is not necessarily text. Never print either stream.
    return subprocess.run(cmd, env=env, capture_output=True, timeout=60)

def check_correct(env, stage):
    result = read_file(env)
    found = sum(label in result.stdout for label in labels)
    if result.returncode != 0 or found != len(labels):
        fail(stage, f"repo-get exit={result.returncode}; expected labels found={found}/{len(labels)}")
    print("ENCRYPTION_CHECK_PASS:", stage, flush=True)
    return result.stdout

environment = os.environ.copy()
key = environment.get("PGBACKREST_REPO1_CIPHER_PASS")
if len(labels) != 2 or not key:
    fail("setup", "expected full/incremental labels or repository key missing")
try:
    ciphertext = file_path.read_bytes()
except OSError:
    fail("setup", "repository metadata file is not readable")
plaintext = check_correct(environment, "correct key")
if not ciphertext or ciphertext == plaintext or any(label in ciphertext for label in labels):
    fail("at rest", "repository file is not distinct from readable metadata")
print("ENCRYPTION_CHECK_PASS: repository metadata encrypted at rest", flush=True)

wrong_environment = environment.copy()
wrong_key = secrets.token_hex(32)
while wrong_key == key:
    wrong_key = secrets.token_hex(32)
wrong_environment["PGBACKREST_REPO1_CIPHER_PASS"] = wrong_key
wrong = read_file(wrong_environment)
if wrong.stdout == plaintext or any(label in wrong.stdout for label in labels):
    fail("wrong key", "expected metadata was unexpectedly readable")
# Check the cryptographic exit code or the actual bytes. A zero exit code can
# still produce unreadable bytes, e.g. when incorrect padding is accepted.
diagnostic = wrong.stderr.lower()
crypto_error = wrong.returncode == 95 or any(word in diagnostic for word in (
    b"cryptoerror", b"decrypt", b"cipher header", b"invalid padding", b"unable to flush"))
if not (crypto_error or (wrong.returncode == 0 and wrong.stdout)):
    fail("wrong key", f"no confirmed decryption result; repo-get exit={wrong.returncode}")
print("ENCRYPTION_CHECK_PASS: wrong key rejected", flush=True)

after = check_correct(environment, "correct key after rejection")
if after != plaintext or file_path.read_bytes() != ciphertext:
    fail("unchanged repository", "metadata changed during read-only checks")
print("ENCRYPTION_READ_TEST_PASS", flush=True)
"""
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "--user", "postgres",
         "backup", "python3", "-", *labels],
        input=code, cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True, timeout=210)
    # Only forward the controlled, secret-free messages produced above.
    for line in result.stdout.splitlines():
        if line.startswith(("ENCRYPTION_CHECK_PASS:", "ENCRYPTION_CHECK_FAIL:", "ENCRYPTION_READ_TEST_PASS")):
            print(line, flush=True)
    assert result.returncode == 0 and "ENCRYPTION_READ_TEST_PASS" in result.stdout, (
        f"Read-only encryption verification failed (exit {result.returncode}); "
        "see ENCRYPTION_CHECK diagnostics above")


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--base",default="http://localhost:3000")
    cli.add_argument("--output",type=Path,required=True)
    cli.add_argument("--headed",action="store_true")
    cli.add_argument("--resume-from",type=Path,help="Validate and reuse full/incremental copies from an interrupted report")
    args=cli.parse_args()
    base=args.base.rstrip("/")
    assert urlsplit(base).hostname in ("localhost","127.0.0.1","::1")
    args.output.mkdir(parents=True,exist_ok=False)
    email=input("Admin email: ").strip()
    password=getpass.getpass("Admin password: ")
    report={"status":"running","checks":[]}
    def save():
        (args.output/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    def record(name,row):
        report["checks"].append({"operation":name,"record":row})
        save()
    save()
    expect.set_options(timeout=30_000)
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=not args.headed)
        context=browser.new_context(viewport={"width":1440,"height":900})
        page=context.new_page()
        token=None
        def list_rows():
            return checked(context.request.get(base+"/api/admin/backups",headers={"Authorization":f"Bearer {token}"}))
        def wait_record(ident):
            deadline=time.monotonic()+900
            while time.monotonic()<deadline:
                current=next((r for r in list_rows() if r["id"]==ident),None)
                if current and current["status"] not in ("QUEUED","RUNNING"):
                    assert current["status"]=="AVAILABLE",current["details"].get("last_error","Backup failed")
                    return current
                page.wait_for_timeout(2000)
            raise RuntimeError("Backup operation timed out; see worker logs")
        def click_job(button,scope,confirm=False):
            with page.expect_response(lambda r:r.request.method=="POST" and "/admin/backups" in r.url,timeout=30_000) as event:
                scope.get_by_role("button",name=button,exact=True).click()
                if confirm:
                    page.get_by_role("button",name="Подтвердить восстановление",exact=True).click()
            return wait_record(checked(event.value,202)["id"])
        try:
            login_ui(page,base,email,password)
            token=page.evaluate("sessionStorage.getItem('dbms-choice.access-token')")
            assert checked(context.request.get(base+"/api/auth/me",headers={"Authorization":f"Bearer {token}"}))["role"]=="admin"
            page.goto(base+"/admin/backups")
            expect(page.get_by_role("heading",name="Резервное копирование и восстановление")).to_be_visible()
            if args.resume_from:
                previous=json.loads(args.resume_from.read_text(encoding="utf-8"))
                saved={c["operation"]: c["record"] for c in previous["checks"] if "record" in c}
                assert {"full","full_restore","incremental"} <= saved.keys(), "Previous report lacks successful prerequisite operations"
                full,full_restore,incr=(saved[name] for name in ("full","full_restore","incremental"))
                current={r["id"]:r for r in list_rows()}
                for prior in (full,full_restore,incr):
                    actual=current.get(prior["id"])
                    assert actual and actual["status"]=="AVAILABLE" and actual["verified_at"], "Previous backup is unavailable or unverified"
                    assert all(actual[k]==prior[k] for k in ("id","backup_type","parent_backup_id","storage_path","checksum")), "Previous backup identity/checksum changed"
                assert full["backup_type"]=="FULL" and full["checksum"] and full["verified_at"] and full["details"]["encrypted"]
                assert full_restore["id"]==full["id"] and full_restore["restored_at"]
                assert full_restore["details"]["restore"]["catalog_matches"] and full_restore["details"]["restore"]["marker_restored"]
                assert current[full["id"]]["restored_at"]==full_restore["restored_at"]
                assert current[full["id"]]["details"]["restore"]==full_restore["details"]["restore"]
                assert incr["backup_type"]=="INCREMENTAL" and incr["parent_backup_id"]==full["id"] and incr["verified_at"]
                report["resumed_from"]=str(Path(args.resume_from.parent.name)/args.resume_from.name)
                for name in ("full","full_restore","incremental"):
                    record(name,saved[name])
                print("PASS prerequisite backups and full restore confirmed from previous report and live API")
            else:
                full=click_job("Полная копия",page)
                assert full["backup_type"]=="FULL" and full["checksum"] and full["verified_at"] and full["details"]["encrypted"]
                record("full",full)
                full_row=page.get_by_role("row").filter(has_text=full["storage_path"])
                full_restore=click_job("Проверить восстановление",full_row,True)
                assert full_restore["restored_at"] and full_restore["details"]["restore"]["catalog_matches"] and full_restore["details"]["restore"]["marker_restored"]
                record("full_restore",full_restore)
                incr=click_job("Инкрементальная копия",page)
                assert incr["backup_type"]=="INCREMENTAL" and incr["parent_backup_id"]==full["id"] and incr["verified_at"]
                record("incremental",incr)
            verify_encryption([full["storage_path"],incr["storage_path"]])
            report["checks"].append({"operation":"encryption_correct_and_wrong_key","status":"PASS"})
            save()
            row=page.get_by_role("row").filter(has_text=incr["storage_path"])
            verified=click_job("Проверить целостность",row)
            record("verify",verified)
            corrupt=click_job("Тест повреждения копии",row)
            assert corrupt["details"]["corruption_detected"]
            record("corruption_detected",corrupt)
            restored=click_job("Проверить восстановление",row,True)
            assert restored["restored_at"] and restored["details"]["restore"]["catalog_matches"] and restored["details"]["restore"]["marker_restored"]
            record("restore",restored)
            expect(row.get_by_text("Восстановлено:",exact=False)).to_be_visible()
            page.screenshot(path=str(args.output/"backup-dashboard.png"),full_page=True)
            report["status"]="PASS";save()
            print("BACKUP E2E PASS")
        except Exception as exc:
            report["status"]="FAIL"
            report["error"]=str(exc).replace(password,"[redacted]") if password else str(exc)
            save()
            page.screenshot(path=str(args.output/"failure.png"),full_page=True)
            raise
        finally:
            browser.close()

if __name__=="__main__":
    main()
