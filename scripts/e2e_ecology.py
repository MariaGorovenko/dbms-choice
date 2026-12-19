"""Local live browser + API acceptance for ecology; uses isolated synthetic data."""
import argparse
import json
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from e2e import checked, login_ui


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://localhost:3000")
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    base = args.base.rstrip("/")
    assert urlsplit(base).hostname in ("localhost", "127.0.0.1", "::1"), "Local test deployment only"
    args.output.mkdir(parents=True, exist_ok=False)
    suffix = secrets.token_hex(5)
    email, password = f"ecology-e2e-{suffix}@example.com", secrets.token_urlsafe(24)
    other_email, other_password = f"ecology-outsider-{suffix}@example.com", secrets.token_urlsafe(24)
    report = {"status": "running", "test_account": email, "checks": []}
    def save():
        (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    def passed(name, **data):
        report["checks"].append({"name": name, "status": "PASS", **data})
        save()
    save()
    expect.set_options(timeout=20_000)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.set_default_timeout(20_000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        token = None
        def api(method, path, status=200, auth=None, **kwargs):
            h = {"Authorization": f"Bearer {auth or token}"} if auth or token else {}
            return checked(context.request.fetch(base + "/api" + path, method=method, headers=h, **kwargs), status)
        def click_post(button, suffix, status):
            with page.expect_response(lambda r: urlsplit(r.url).path.endswith(suffix) and r.request.method == "POST") as event:
                page.get_by_role("button", name=button, exact=True).click()
            return checked(event.value, status)
        try:
            api("POST", "/auth/register", 201, data={"email": email, "password": password, "full_name": "Ecology E2E " + suffix})
            login_ui(page, base, email, password)
            token = page.evaluate("sessionStorage.getItem('dbms-choice.access-token')")
            assert token and api("GET", "/auth/me")["role"] == "analyst"
            page.get_by_role("link", name="Экология данных", exact=True).click()
            expect(page.get_by_text("Нет зарегистрированных источников", exact=True)).to_be_visible()
            passed("empty dashboard")
            page.get_by_role("link", name="Зарегистрировать источник", exact=True).click()
            page.get_by_label("Название источника").fill("Ecology E2E " + suffix)
            page.get_by_role("checkbox", name="Создать демонстрационные файлы").set_checked(True)
            source = click_post("Зарегистрировать источник", "/ecology/inventory/sources", 201)
            sid = source["id"]
            report["source_id"] = sid
            page.get_by_role("link", name="Экология данных", exact=True).click()
            path = f"/ecology/sources/{sid}"
            expect(page.get_by_role("heading", name="Экологический дашборд")).to_be_visible()
            expect(page.get_by_role("button", name="Выполнить экологическую оценку")).to_be_enabled()
            click_post("Выполнить экологическую оценку", path + "/assessments", 409)
            expect(page.get_by_text("Для оценки нужен активный источник", exact=False)).to_be_visible()
            scan = click_post("Сканировать источник", path + "/scans", 201)
            assert scan["status"] == "completed" and scan["assets_found"] == 7
            expect(page.get_by_text("Сканирование завершено. Можно выполнить оценку.", exact=True)).to_be_visible()
            overview = api("GET", "/ecology/overview")
            assert overview["sources_found"] == 1 and overview["assets_found"] == 7 and overview["users"] is None
            passed("real filesystem scan and overview", scan_id=scan["id"], size_bytes=overview["total_size_bytes"])
            result = click_post("Выполнить экологическую оценку", path + "/assessments", 201)
            aid = result["assessment_id"]
            expect(page.get_by_text("Экологическая оценка — сохраненный снимок", exact=True)).to_be_visible()
            before = api("GET", f"/ecology/assessments/{aid}")
            assert before["estimated_cost"] is None and before["estimated_energy_kwh"] is None
            assert before["ecology_score"] == scan["details"]["summary"]["ecology_score"]
            assert before["calculation_details"]["potential_optimization_bytes"] == scan["details"]["summary"]["potential_optimization_bytes"]
            extended = before["calculation_details"]["extended_metrics"]
            assert extended["score"] is not None and extended["compression_ratio"] is not None
            assert extended["compression_coverage"] == 1 and extended["weights"] == {"volume":.25,"redundancy":.25,"freshness":.25,"quality":.25}
            expect(page.get_by_text("Взвешенная экологическая оценка (четыре группы)",exact=True)).to_be_visible()
            passed("weighted index and measured compression",score=extended["score"],compression_ratio=extended["compression_ratio"])
            passed("actual saved assessment and unknown coefficients", assessment_id=aid, score=before["ecology_score"],
                   potential_bytes=before["calculation_details"]["potential_optimization_bytes"])
            page.get_by_label("Порог давности", exact=True).fill("600")
            page.get_by_label("Коэффициент стоимости").fill("50")
            page.get_by_label("Коэффициент энергии").fill("2")
            page.get_by_role("heading", name="Экологический дашборд").click()
            result = click_post("Выполнить экологическую оценку", path + "/assessments", 201)
            second = api("GET", f"/ecology/assessments/{result['assessment_id']}")
            assert second["calculation_details"]["methodology"]["stale_days"] == 600
            assert second["calculation_details"]["monthly_cost_per_gb"] == 50
            assert second["calculation_details"]["annual_kwh_per_gb"] == 2
            expect(page.get_by_role("button", name="Открыть оценку")).to_have_count(2)
            assert len(api("GET", path + "/assessments")) == 2
            assert api("GET", f"/ecology/assessments/{aid}") == before
            passed("real history and unchanged original snapshot", assessments=[aid, second["id"]])
            page.screenshot(path=str(args.output / "ecology-dashboard.png"), full_page=True)
            # An independent token cannot read or mutate the first user's source.
            api("POST", "/auth/register", 201, data={"email": other_email, "password": other_password, "full_name": "Ecology outsider"})
            other = checked(context.request.post(base + "/api/auth/login", form={"username": other_email, "password": other_password}))["access_token"]
            assert api("GET", "/ecology/overview", auth=other)["sources_found"] == 0
            api("GET", f"/ecology/assessments/{aid}", 404, auth=other)
            api("POST", path + "/retention/policies", 403, data={"name": "Forbidden", "retention_days": 365, "action": "DELETE"})
            passed("role and source isolation")
            assert not errors, errors
            report["status"] = "PASS"
            save()
            print("ECOLOGY E2E PASS")
        except Exception as exc:
            report["status"] = "FAIL"
            report["error"] = str(exc).replace(password, "[redacted]").replace(other_password, "[redacted]")
            save()
            page.screenshot(path=str(args.output / "failure.png"), full_page=True)
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    main()
