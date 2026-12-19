"""Real browser backup/restore demonstration; never restores onto the live DB."""
import argparse
import getpass
import json
from pathlib import Path
import time
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright
from e2e import checked, login_ui


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--base",default="http://localhost:3000")
    cli.add_argument("--output",type=Path,required=True)
    cli.add_argument("--headed",action="store_true")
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
            full=click_job("Полная копия",page)
            assert full["backup_type"]=="FULL" and full["checksum"] and full["verified_at"] and full["details"]["encrypted"]
            record("full",full)
            incr=click_job("Инкрементальная копия",page)
            assert incr["backup_type"]=="INCREMENTAL" and incr["parent_backup_id"]==full["id"] and incr["verified_at"]
            record("incremental",incr)
            row=page.get_by_role("row").filter(has_text=incr["storage_path"])
            verified=click_job("Проверить целостность",row)
            record("verify",verified)
            corrupt=click_job("Тест повреждения копии",row)
            assert corrupt["details"]["corruption_detected"]
            record("corruption_detected",corrupt)
            restored=click_job("Проверить восстановление",row,True)
            assert restored["restored_at"] and restored["details"]["restore"]["catalog_matches"] and restored["details"]["restore"]["marker_restored"]
            record("restore",restored)
            expect(page.get_by_text("Восстановлено:",exact=False)).to_be_visible()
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
