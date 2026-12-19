"""Cross-contour acceptance: real browser, API, filesystem and optional service faults.

Runs only against the local Compose deployment. Mutates only new synthetic test
accounts, sources, policies and their own reports. Never replaces PGDATA, modifies
the verified catalog, removes a Docker volume or touches existing user files.
"""
import argparse
import getpass
import hashlib
import json
import secrets
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from playwright.sync_api import expect, sync_playwright
from e2e import ROOT, checked, login_ui
from e2e_final import BASE, BASE_SCORES, SHOP, check_facts

PROJECT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compose(*args, capture=False):
    result = subprocess.run(["docker", "compose", *args], cwd=PROJECT, check=True,
                            timeout=120, text=True, capture_output=capture)
    return result.stdout.strip() if capture else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://localhost:3000")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--outage-and-restart", action="store_true",
                        help="Temporarily stop/start local Redis; restart api, frontend, lifecycle. No DB/backup restart.")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    assert urlsplit(base).hostname in ("localhost", "127.0.0.1", "::1"), "Local test deployment only"
    args.output.mkdir(parents=True, exist_ok=False)
    suffix = secrets.token_hex(5)
    test_name = f"System E2E {suffix}"
    email = f"system-e2e-{suffix}@example.com"
    outsider_email = f"system-outsider-{suffix}@example.com"
    password = secrets.token_urlsafe(24)
    admin_email = input("Existing admin email: ").strip()
    admin_password = getpass.getpass("Existing admin password: ")
    report = {"status": "RUNNING", "test_account": email, "checks": [],
              "outage_requested": args.outage_and_restart}
    start = time.monotonic()
    current = "setup"
    promoted = False
    owner_id = None
    admin_token = None
    test_token = None
    other = None

    def save():
        (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    def passed(name, **details):
        report["checks"].append({"name": name, "status": "PASS", **details})
        save()
        print("PASS", name, flush=True)

    save()
    expect.set_options(timeout=30000)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        owner = browser.new_context(viewport={"width": 1440, "height": 900})
        admin = browser.new_context(viewport={"width": 1440, "height": 900})
        page = owner.new_page()
        apage = admin.new_page()
        errors = []
        for pg in (page, apage):
            pg.set_default_timeout(30000)
            pg.on("pageerror", lambda error: errors.append(str(error)))

        def api(method, path, status=200, token=None, **kw):
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            return checked(owner.request.fetch(base + "/api" + path, method=method, headers=headers, **kw), status)

        def token_of(pg):
            result = pg.evaluate("sessionStorage.getItem('dbms-choice.access-token')")
            assert result
            return result

        def click_request(pg, button, path, method, status, scope=None, confirm=None):
            target = scope if scope is not None else pg
            with pg.expect_response(lambda r: urlsplit(r.url).path == "/api" + path
                                    and r.request.method == method) as event:
                target.get_by_role("button", name=button, exact=True).click()
                if confirm is not None:
                    pg.get_by_role("button", name=confirm, exact=True).click()
            return checked(event.value, status)

        def select(pg, label, option):
            pg.get_by_role("combobox", name=label, exact=True).click()
            pg.locator(".ant-select-dropdown:visible").get_by_text(option, exact=True).click()

        def wait_ready(timeout=90):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    if api("GET", "/health", timeout=4000) == {"status":"ok", "database":"ok", "redis":"ok"}:
                        return
                except Exception:
                    pass
                time.sleep(2)
            raise RuntimeError("Local API did not become healthy")

        def make_ranking(label):
            creation = api("POST", ROOT+"/drafts", 201, test_token, data={"name":f"{test_name} {label}", "description":SHOP})
            path = ROOT+"/drafts/"+creation["id"]
            draft = creation["draft"]
            for code, (value, weight, mandatory) in BASE.items():
                draft = api("POST", path+"/answers", token=test_token, data={"expected_revision":draft["revision"],"code":code,"value":value,"status":"confirmed"})
            draft = api("PUT", path+"/policy", token=test_token, data={"expected_revision":draft["revision"],
                        "decisions":{c:{"weight":v[1],"mandatory":v[2]} for c,v in BASE.items()}})
            result = api("POST", path+"/run", token=test_token, data={"expected_revision":draft["revision"],"with_llm":False})
            facts = result["report"]["facts"]
            check_facts(facts, BASE, BASE_SCORES, "ranked")
            history = api("GET", ROOT+"/history?draft_id="+creation["id"], token=test_token)
            assert len(history)==1
            return history[0]["id"], facts

        def snapshot(hid):
            return api("GET", ROOT+"/history/"+hid, token=test_token)["snapshot"]

        def file_rows():
            return page.locator(".ant-card").filter(has=page.get_by_text("Текущий реестр файлов",exact=True)).locator("tbody tr[data-row-key]")

        try:
            current = "health, public page, accounts"
            wait_ready()
            page.goto(base+"/about")
            expect(page.get_by_role("heading",name="Об авторе")).to_be_visible()
            expect(page.get_by_text("Горовенко Мария",exact=True)).to_be_visible()
            expect(page.get_by_text("ИД23-2",exact=True)).to_be_visible()
            page.screenshot(path=str(args.output/"01-about.png"),full_page=True)
            api("GET", "/admin/users", 401)
            owner_user = api("POST", "/auth/register", 201, data={"email":email,"password":password,"full_name":test_name})
            owner_id = owner_user["id"]
            api("POST", "/auth/register", 201, data={"email":outsider_email,"password":password,"full_name":f"Outsider {suffix}"})
            other = api("POST", "/auth/login", form={"username":outsider_email,"password":password})["access_token"]
            login_ui(page,base,email,password)
            test_token = token_of(page)
            login_ui(apage,base,admin_email,admin_password)
            admin_token = token_of(apage)
            assert api("GET","/auth/me",token=admin_token)["role"]=="admin"
            for endpoint in ("/admin/users","/admin/audit","/admin/backups"):
                api("GET",endpoint,403,test_token)
            passed("author, authentication, role isolation")

            current = "baseline selection"
            hid, facts = make_ranking("before")
            original = snapshot(hid)
            page.goto(base+"/history/"+hid)
            expect(page.get_by_text("Исторический снимок",exact=True)).to_be_visible()
            page.screenshot(path=str(args.output/"02-selection-before.png"),full_page=True)
            api("GET",ROOT+"/history/"+hid,404,other)
            catalog_before = api("GET","/dbms?limit=100",token=test_token)
            criteria_before = api("GET","/criteria?limit=100",token=test_token)
            assert len(catalog_before)>=5 and len(criteria_before)>=25
            passed("baseline selection and immutable report",history_id=hid,scores=BASE_SCORES)

            current = "real role changes in browser"
            apage.goto(base+"/admin/users")
            expect(apage.get_by_role("heading",name="Управление пользователями")).to_be_visible()
            search=apage.get_by_label("Поиск пользователей")
            search.fill(email)
            search.press("Enter")
            row=apage.get_by_role("row").filter(has_text=email)
            expect(row).to_be_visible()
            role_path="/admin/users/"+owner_id+"/role"
            # Set before the click, so cleanup also covers a lost response.
            promoted=True
            with apage.expect_response(lambda r: urlsplit(r.url).path=="/api"+role_path and r.request.method=="PATCH") as event:
                row.get_by_role("button",name="Изменить роль").click()
                apage.get_by_role("dialog").get_by_role("button",name="Подтвердить").click()
            assert checked(event.value)["role"]=="admin"
            assert api("GET","/auth/me",token=test_token)["role"]=="admin"
            api("GET","/admin/users",token=test_token)
            expect(row.get_by_text("Администратор",exact=True)).to_be_visible()
            with apage.expect_response(lambda r: urlsplit(r.url).path=="/api"+role_path and r.request.method=="PATCH") as event:
                row.get_by_role("button",name="Изменить роль").click()
                apage.get_by_role("dialog").get_by_role("button",name="Подтвердить").click()
            assert checked(event.value)["role"]=="analyst"
            assert api("GET","/auth/me",token=test_token)["role"]=="analyst"
            promoted=False
            api("GET","/admin/users",403,test_token)
            expect(row.get_by_text("Аналитик",exact=True)).to_be_visible()
            apage.screenshot(path=str(args.output/"03-users.png"),full_page=True)
            passed("role promotion and demotion; old token respects current role")

            current = "manual metadata browser CRUD"
            page.goto(base+"/metadata")
            expect(page.get_by_role("heading",name="Ручной реестр метаданных")).to_be_visible()
            page.get_by_label("Название ручного источника").fill("Manual "+suffix)
            src=click_request(page,"Создать ручной источник","/ecology/sources","POST",201)
            mp=f"/ecology/sources/{src['id']}/assets"
            page.get_by_role("button",name="Добавить объект").click()
            dialog=page.get_by_role("dialog")
            dialog.get_by_label("Наименование",exact=True).fill("test-metadata.json")
            dialog.get_by_label("Тип",exact=True).fill("report")
            dialog.get_by_label("Размер, Б",exact=True).fill("123")
            meta=click_request(page,"Сохранить",mp,"POST",201,scope=dialog)
            aid=meta["id"]
            assert meta["size_bytes"]==123
            row=page.get_by_role("row").filter(has_text="test-metadata.json")
            expect(row).to_be_visible()
            row.get_by_role("button",name="Изменить").click()
            dialog.get_by_label("Наименование",exact=True).fill("changed-metadata.json")
            dialog.get_by_label("Размер, Б",exact=True).fill("456")
            updated=click_request(page,"Сохранить",mp+"/"+aid,"PUT",200,scope=dialog)
            assert updated["size_bytes"]==456 and updated["path_or_name"]=="changed-metadata.json"
            api("POST",mp,422,test_token,data={"path_or_name":"invalid","asset_type":"report","size_bytes":-1})
            api("GET",mp,404,other)
            api("DELETE",mp+"/"+aid,404,other)
            row=page.get_by_role("row").filter(has_text="changed-metadata.json")
            expect(row).to_be_visible()
            page.screenshot(path=str(args.output/"04-metadata.png"),full_page=True)
            click_request(page,"Удалить",mp+"/"+aid,"DELETE",204,scope=row,confirm="OK")
            assert api("GET",mp,token=test_token)==[]
            logs=api("GET","/admin/audit?q=data_assets",token=admin_token)
            assert {x["action"] for x in logs if x["entity_id"]==aid}=={"CREATE","UPDATE","DELETE"}
            passed("manual metadata create/edit/delete and audit",asset_id=aid)

            current = "filesystem inventory and search"
            page.goto(base+"/inventory")
            demo_name="System demo "+suffix
            page.get_by_label("Название источника").fill(demo_name)
            page.get_by_role("checkbox",name="Создать демонстрационные файлы").set_checked(True)
            src=click_request(page,"Зарегистрировать источник","/ecology/inventory/sources","POST",201)
            sid=str(UUID(src["id"]))
            assert src["demo"] and src["inventory_directory"]==f"inventory-data/{sid}"
            report["demo_source_id"]=sid
            folder=PROJECT/"inventory-data"/sid
            assert folder.is_dir() and not folder.is_symlink()
            sp=f"/ecology/sources/{sid}"
            scan=click_request(page,"Сканировать источник",sp+"/scans","POST",201)
            assert scan["status"]=="completed" and scan["assets_found"]==7
            rows=api("GET",sp+"/assets",token=test_token)
            byname={r["path_or_name"]:r for r in rows}
            assert set(byname)=={"orders.csv","orders_copy.csv","report_v1.json","report_v2.json","old_export.json","backup.sql","readme.txt"}
            assert len(rows)==7 and all((folder/name).is_file() and not (folder/name).is_symlink()
                                        and digest(folder/name)==a["content_hash"] for name,a in byname.items())
            backup_sha=digest(folder/"backup.sql")
            assert byname["orders.csv"]["content_hash"]==byname["orders_copy.csv"]["content_hash"]
            expect(file_rows()).to_have_count(7)
            page.get_by_label("Поиск по метаданным").fill("orders_copy.csv")
            expect(file_rows()).to_have_count(1)
            expect(file_rows().first).to_contain_text("orders_copy.csv")
            page.get_by_label("Поиск по метаданным").fill("")
            max_size=max(r["size_bytes"] for r in rows)
            page.get_by_label("Минимальный объем (Б)").fill(str(max_size+1))
            expect(file_rows()).to_have_count(0)
            page.get_by_label("Минимальный объем (Б)").fill("")
            expect(file_rows()).to_have_count(7)
            page.get_by_label("Обращение до").fill("2100-01-01")
            known=sum(bool(r["accessed_at_source"]) for r in rows)
            expect(file_rows()).to_have_count(known)
            page.get_by_label("Обращение до").fill("")
            expect(file_rows()).to_have_count(7)
            page.screenshot(path=str(args.output/"05-inventory.png"),full_page=True)
            api("GET",sp+"/assets",404,other)
            api("POST","/ecology/inventory/sources",422,test_token,data={"name":"unsafe","path":"/etc"})
            passed("real file SHA-256, duplicate, search, volume/date filters and isolation",scan_id=scan["id"])

            current = "ecology baseline"
            assessment=api("POST",sp+"/assessments",201,test_token,data={"stale_days":365,"monthly_cost_per_gb":50,"annual_kwh_per_gb":2})
            e_id=assessment["assessment_id"]
            eco_original=api("GET",f"/ecology/assessments/{e_id}",token=test_token)
            assert eco_original["calculation_details"]["extended_metrics"]["score"] is not None

            current = "real lifecycle through browser and periodic worker"
            lp=sp+"/retention"
            api("POST",lp+"/policies",403,test_token,data={"name":"denied","retention_days":365,"action":"DELETE"})
            apage.goto(base+"/lifecycle")
            select(apage,"Источник для политик",demo_name+" (демо)")
            expect(apage.get_by_label("Название политики")).to_be_visible()
            apage.get_by_label("Название политики").fill("System lifecycle "+suffix)
            select(apage,"Категория политики","Выгрузки")
            select(apage,"Действие политики","Удалять с подтверждением")
            policy=click_request(apage,"Создать политику",lp+"/policies","POST",201)
            view=api("GET",lp,token=admin_token)
            candidates={c["path"]:c for c in view["candidates"]}
            assert set(candidates)=={"orders_copy.csv","report_v1.json","old_export.json"}
            candidate=candidates["orders_copy.csv"]
            api("POST",lp+"/delete",409,admin_token,data={"asset_id":candidate["asset_id"],"confirmation_id":str(uuid4())})
            api("POST",lp+"/confirm",409,admin_token,data={"asset_id":byname["backup.sql"]["id"],"content_hash":backup_sha,"confirmed":True})
            row=apage.get_by_role("row").filter(has_text="orders_copy.csv").filter(has=apage.get_by_role("button",name="Подтвердить удаление"))
            confirmation=click_request(apage,"Подтвердить удаление",lp+"/confirm","POST",201,scope=row,confirm="Подтвердить")
            assert (folder/"orders_copy.csv").is_file()
            row=apage.get_by_role("row").filter(has_text="orders_copy.csv").filter(has=apage.get_by_role("button",name="Фактически удалить"))
            removed=click_request(apage,"Фактически удалить",lp+"/delete","POST",200,scope=row,confirm="Удалить файл")
            assert removed["deleted_bytes"]==candidate["size_bytes"] and not (folder/"orders_copy.csv").exists()
            api("POST",lp+"/delete",409,admin_token,data={"asset_id":candidate["asset_id"],"confirmation_id":confirmation["confirmation_id"]})
            assert digest(folder/"backup.sql")==backup_sha
            apage.get_by_role("row").filter(has_text=policy["name"]).get_by_role("button",name="Редактировать").click()
            select(apage,"Действие политики","Архивировать")
            click_request(apage,"Сохранить изменения",lp+"/policies/"+policy["id"],"PUT",200)
            # Do NOT click manual apply: verify the real periodic worker.
            deadline=time.monotonic()+180
            while time.monotonic()<deadline:
                view=api("GET",lp,token=admin_token)
                if sum(a["status"]=="ARCHIVED" for a in view["assets"])==2:
                    break
                apage.wait_for_timeout(3000)
            else:
                raise AssertionError("Periodic lifecycle worker did not archive two eligible files")
            for name in ("report_v1.json","old_export.json"):
                asset=byname[name]
                assert not (folder/name).exists()
                assert digest(folder/".retention"/asset["id"])==asset["content_hash"]
            assert digest(folder/"backup.sql")==backup_sha
            actions={a["action"] for a in view["activity"]}
            assert {"RETENTION_POLICY_CREATE","RETENTION_POLICY_UPDATE","RETENTION_DELETE_CONFIRMED","RETENTION_DELETE","RETENTION_ARCHIVE"}<=actions
            assert sum(a["action"]=="RETENTION_ARCHIVE" and a["actor_id"] is None for a in view["activity"])==2
            assert api("POST",lp+"/apply",token=admin_token)["archived"]==0
            apage.reload()
            expect(apage.get_by_role("heading",name="Жизненный цикл данных")).to_be_visible()
            select(apage,"Источник для политик",demo_name+" (демо)")
            expect(apage.get_by_text("Фактическое удаление",exact=True)).to_be_visible()
            apage.screenshot(path=str(args.output/"06-lifecycle.png"),full_page=True)
            passed("confirmed deletion, replay rejected, automatic archive, SHA-256 preserved, backup protected",
                   deleted_bytes=view["deleted_bytes"],archived_bytes=view["archived_bytes"])

            current = "new ecological evaluation and historical immutability"
            resc=api("POST",sp+"/scans",201,test_token,data={})
            assert resc["assets_found"]==4 and resc["status"]=="completed"
            second=api("POST",sp+"/assessments",201,test_token,data={"stale_days":365,"monthly_cost_per_gb":50,"annual_kwh_per_gb":2})
            assert api("GET",f"/ecology/assessments/{e_id}",token=test_token)==eco_original
            assert api("GET",f"/ecology/scans/{scan['id']}",token=test_token)["details"]==scan["details"]
            updated_eco=api("GET",f"/ecology/assessments/{second['assessment_id']}",token=test_token)
            assert updated_eco["total_size_bytes"] < eco_original["total_size_bytes"]
            assert snapshot(hid)==original
            passed("rescan, ecological change, both historic snapshots unchanged",
                   original_volume=eco_original["total_size_bytes"],new_volume=updated_eco["total_size_bytes"])

            current = "administrative audit UI"
            apage.goto(base+"/admin/audit")
            expect(apage.get_by_role("heading",name="Журнал операций")).to_be_visible()
            search=apage.get_by_placeholder("Пользователь, операция или сущность")
            search.fill(test_name)
            search.press("Enter")
            expect(apage.get_by_text(aid,exact=True).first).to_be_visible()
            apage.screenshot(path=str(args.output/"07-audit.png"),full_page=True)
            passed("audit browser search")

            if args.outage_and_restart:
                current="Redis outage and fail-open ranking"
                assert api("GET","/dbms?limit=100",token=test_token)==catalog_before
                # Read the exact key for the current committed catalog revision.
                # Never inspect values or secrets and never FLUSH Redis.
                key=compose("exec","-T","api","python","-c",
                    "from app.database import SessionLocal; from app.catalog_cache import cache_revision,cache_key; "
                    "s=SessionLocal(); print(cache_key(cache_revision(s),'dbms',{'limit':100,'sort':'name','descending':False})); s.close()",
                    capture=True)
                assert key.startswith("dbms-choice:catalog:v1:") and "\n" not in key
                ttl=int(compose("exec","-T","redis","redis-cli","TTL",key,capture=True))
                assert ttl>0, "Catalog response did not create a cache key with TTL"
                passed("actual Redis catalog key with positive TTL",ttl_seconds=ttl)
                try:
                    compose("stop","redis")
                    health=api("GET","/health",503)
                    assert health["detail"]["database"]=="ok" and health["detail"]["redis"]=="error"
                    assert api("GET","/dbms?limit=100",token=test_token)==catalog_before
                    assert api("GET","/criteria?limit=100",token=test_token)==criteria_before
                    offline_id, _=make_ranking("Redis offline")
                    assert snapshot(hid)==original
                    passed("real Redis outage; PostgreSQL fallback and ranking succeeded",history_id=offline_id)
                finally:
                    compose("start","redis")
                    wait_ready()
                current="container restart and persistence"
                compose("restart","api","frontend","lifecycle")
                wait_ready()
                assert snapshot(hid)==original
                assert api("GET",f"/ecology/assessments/{e_id}",token=test_token)==eco_original
                assert api("GET",lp,token=admin_token)["deleted_bytes"]==view["deleted_bytes"]
                passed("restart preserved history, ecology assessments and lifecycle status")
            else:
                report["checks"].append({"name":"real Redis outage and service restart","status":"NOT_RUN"})

            current="post-ecology regression"
            new_id,new_facts=make_ranking("after")
            assert snapshot(hid)==original
            assert api("GET","/dbms?limit=100",token=test_token)==catalog_before
            assert api("GET","/criteria?limit=100",token=test_token)==criteria_before
            assert [(a["name"],a["score"],a["eligible"]) for a in new_facts["candidates"]]==[(a["name"],a["score"],a["eligible"]) for a in facts["candidates"]]
            page.goto(base+"/history/"+new_id)
            expect(page.get_by_text("Исторический снимок",exact=True)).to_be_visible()
            page.screenshot(path=str(args.output/"08-selection-after.png"),full_page=True)
            assert not errors, f"JavaScript page exceptions: {len(errors)}"
            passed("same verified catalog, identical ranking, no browser exceptions",history_id=new_id)
            report["status"]="PASS" if args.outage_and_restart else "PASS_WITH_SKIPPED_FAULT_TESTS"
            print("SYSTEM E2E",report["status"],flush=True)
        except Exception as exc:
            report["status"]="FAIL"
            report["failed_stage"]=current
            message=str(exc)
            for secret in (password,admin_password,test_token,admin_token,other):
                if secret:
                    message=message.replace(secret,"[redacted]")
            report["error"]=message
            # No failure screenshot of login forms (admin password may still be entered).
            if "/login" not in page.url:
                try:
                    page.screenshot(path=str(args.output/"failure.png"),full_page=True)
                except Exception:
                    pass
            raise
        finally:
            if promoted and owner_id and admin_token:
                try:
                    api("PATCH","/admin/users/"+owner_id+"/role",token=admin_token,data={"role":"analyst"})
                    report["role_cleanup"]="PASS"
                except Exception:
                    report["role_cleanup"]="FAILED: restore analyst role of test_account manually"
                    report["status"]="FAIL"
            report["elapsed_seconds"]=round(time.monotonic()-start,2)
            save()
            browser.close()


if __name__=="__main__":
    main()
