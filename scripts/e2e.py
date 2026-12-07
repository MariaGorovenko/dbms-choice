"""Browser + live API acceptance checks for a local DBMS Choice deployment.

Creates two isolated test accounts and archived test reports; no catalog writes.
Run with a separate Playwright environment, never against production.
"""
import argparse
import getpass
import re
import secrets
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = '/requirements-workflow'


def checked(response, status=200):
    assert response.status == status, f'{urlsplit(response.url).path}: expected {status}, got {response.status}'
    return response.json() if response.body() else None


def login_ui(page, base, email, password):
    page.goto(base + '/login')
    page.get_by_label('Электронная почта').fill(email)
    page.get_by_label('Пароль', exact=True).fill(password)
    page.locator('form').get_by_role('button', name='Войти', exact=True).click()
    expect(page.get_by_role('heading', name='Личный кабинет')).to_be_visible()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default='http://localhost:3000')
    parser.add_argument('--headed', action='store_true')
    parser.add_argument('--with-llm', action='store_true', help='Also call the real GigaChat API')
    parser.add_argument('--admin', action='store_true', help='Check admin pages with an existing account (read-only)')
    args = parser.parse_args()
    expect.set_options(timeout=20_000)
    base = args.base.rstrip('/')
    assert urlsplit(base).hostname in ('localhost', '127.0.0.1', '::1'), 'Only local test deployments are supported'
    suffix = secrets.token_hex(5)
    email = f'e2e-{suffix}@example.com'
    password = secrets.token_urlsafe(24)
    name = f'E2E {suffix}'
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        context = browser.new_context(viewport={'width': 1440, 'height': 900})
        page = context.new_page()
        page.set_default_timeout(20_000)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        request = context.request

        def api(method, path, *, status=200, token=None, **kwargs):
            headers = {'Authorization': f'Bearer {token}'} if token else {}
            return checked(request.fetch(base + '/api' + path, method=method, headers=headers, **kwargs), status)

        try:
            assert api('GET', '/health') == {'status': 'ok', 'database': 'ok', 'redis': 'ok'}
            api('GET', '/auth/me', status=401)
            api('GET', '/auth/me', token='invalid', status=401)
            page.goto(base + '/dashboard')
            expect(page).to_have_url(re.compile(r'/login$'))
            page.goto(base + '/register')
            page.get_by_label('Имя и фамилия').fill(name)
            page.get_by_label('Электронная почта').fill(email)
            page.get_by_label('Пароль', exact=True).fill(password)
            page.get_by_label('Повторите пароль').fill(password)
            page.get_by_role('button', name='Зарегистрироваться').click()
            expect(page).to_have_url(re.compile(r'/login$'))
            login_ui(page, base, email, password)
            page.reload()
            expect(page.get_by_role('heading', name='Личный кабинет')).to_be_visible()
            token = page.evaluate("sessionStorage.getItem('dbms-choice.access-token')")
            assert token and api('GET', '/auth/me', token=token)['role'] == 'analyst'
            api('GET', '/auth/admin-check', status=403, token=token)
            page.goto(base + '/admin/values')
            expect(page.get_by_text('У вас нет прав администратора')).to_be_visible()
            print('PASS registration, authentication, reload and role restrictions', flush=True)

            catalog = api('GET', ROOT + '/catalog', token=token)['criteria']
            sql = next(c for c in catalog if c['code'] == 'sql_queries')
            assert len(catalog) >= 25
            assert len(api('GET', ROOT + '/templates', token=token)) >= 5
            page.goto(base + '/selection/new')
            page.get_by_label('Название подбора').fill(name)
            page.get_by_label('Назначение, данные, нагрузка и ограничения').fill('Интернет-магазин. Требуется поддержка SQL-запросов.')
            page.get_by_role('button', name='Создать черновик и продолжить').click()
            expect(page).to_have_url(re.compile(r'/selection/[0-9a-f-]+\?step=2$'))
            draft_id = urlsplit(page.url).path.split('/')[-1]
            path = ROOT + '/drafts/' + draft_id
            draft = api('GET', path, token=token)
            assert not api('GET', path + '/readiness', token=token)['ready']
            api('POST', path + '/run', token=token, status=422, data={'expected_revision': draft['revision'], 'with_llm': False})
            # Simulated HTTP 503: verifies the browser fallback, not the real provider.
            pattern = '**/api/requirements-workflow/drafts/*/analyze'
            page.route(pattern, lambda route: route.fulfill(status=503, json={'detail': 'Simulated LLM outage'}))
            page.get_by_role('button', name='Анализировать описание с GigaChat').click()
            expect(page.get_by_text('GigaChat недоступна.', exact=False)).to_be_visible()
            page.unroute(pattern)
            page.get_by_role('button', name='К требованиям (можно без ИИ)').click()
            # A second client edits the draft while the browser still has the old revision.
            draft = api('PATCH', path, token=token, data={'expected_revision': draft['revision'], 'name': name + ' updated'})
            editor = page.locator('article.requirement-row').filter(has=page.get_by_label(sql['name'], exact=True))
            editor.get_by_label(sql['name'], exact=True).select_option('true')
            editor.get_by_role('button', name='Подтвердить', exact=True).click()
            expect(page.get_by_role('button', name='Повторить моё изменение')).to_be_visible()
            page.get_by_role('button', name='Повторить моё изменение').click()
            expect(editor.get_by_text('Подтверждено', exact=True)).to_be_visible()
            assert api('GET', path, token=token)['answers']['sql_queries']['status'] == 'confirmed'
            page.get_by_role('button', name='Продолжить', exact=True).click()
            page.get_by_role('checkbox', name='Обязательный критерий').check()
            page.get_by_role('button', name='Сохранить приоритеты и продолжить').click()
            page.get_by_role('checkbox', name='Дополнить математический рейтинг анализом GigaChat').uncheck()
            page.get_by_role('button', name='Рассчитать рейтинг').click()
            expect(page).to_have_url(re.compile(r'/report$'))
            expect(page.get_by_text('Математический рейтинг', exact=True)).to_be_visible()
            for tab in ('Сравнение', 'Расчёт', 'Данные', 'ИИ-анализ'):
                page.get_by_role('tab', name=tab, exact=True).click()
                expect(page.get_by_role('tabpanel')).to_be_visible()
            expect(page.get_by_text('Интеллектуальный анализ не запрашивался', exact=True)).to_be_visible()
            draft = api('GET', path, token=token)
            report = draft['last_report']
            assert report['commentary_status'] == 'not_requested'
            facts = report['facts']
            assert [r['code'] for r in facts['requirements']] == ['sql_queries']
            assert any(c['eligible'] for c in facts['candidates'])
            # Compare against actual seeded characteristics, not invented assumptions.
            criteria = api('GET', '/criteria?limit=100', token=token)
            cid = next(c['id'] for c in criteria if c['code'] == 'sql_queries')
            for c in facts['candidates']:
                values = api('GET', '/dbms/' + str(c['identifier']) + '/values', token=token)
                actual = next((v['value_bool'] for v in values if v['criterion_id'] == cid), None)
                assert c['eligible'] == (actual is True)
                assert float(c['score']) == (100 if actual is True else 0)
            page.reload()
            expect(page.get_by_text('Математический рейтинг', exact=True)).to_be_visible()
            print('PASS wizard, simulated LLM outage, revision conflict and report', flush=True)

            history = api('GET', ROOT + '/history?draft_id=' + draft_id, token=token)
            assert len(history) == 1
            first_id = history[0]['id']
            first = api('GET', ROOT + '/history/' + first_id, token=token)['snapshot']
            # Another user cannot read or mutate the test draft/report.
            second_email = f'e2e-other-{suffix}@example.com'
            api('POST', '/auth/register', status=201, data={'email': second_email, 'password': password, 'full_name': 'E2E other'})
            other = api('POST', '/auth/login', form={'username': second_email, 'password': password})['access_token']
            api('GET', path, token=other, status=404)
            api('GET', ROOT + '/history/' + first_id, token=other, status=404)
            api('DELETE', path + f'?expected_revision={draft["revision"]}', token=other, status=404)
            api('DELETE', path + '?expected_revision=0', token=token, status=409)
            # Change only the relative weight, repeat the calculation and preserve the first snapshot.
            draft = api('PUT', path + '/policy', token=token, data={'expected_revision': draft['revision'], 'decisions': {'sql_queries': {'weight': 8, 'mandatory': True}}})
            assert not draft.get('last_report')
            second = api('POST', path + '/run', token=token, data={'expected_revision': draft['revision'], 'with_llm': args.with_llm}, timeout=300_000)
            assert second['report']['commentary_status'] in (('generated', 'unavailable') if args.with_llm else ('not_requested',))
            assert [(c['key'], c['eligible'], c['score']) for c in second['report']['facts']['candidates']] == [(c['key'], c['eligible'], c['score']) for c in facts['candidates']]
            assert len(api('GET', ROOT + '/history?draft_id=' + draft_id, token=token)) == 2
            assert api('GET', ROOT + '/history/' + first_id, token=token)['snapshot'] == first
            page.goto(base + '/history/' + first_id)
            expect(page.get_by_text('Исторический снимок', exact=True)).to_be_visible()
            assert api('DELETE', path + f'?expected_revision={second["revision"]}', token=token)['mode'] == 'archived'
            api('GET', path, token=token, status=404)
            assert api('GET', ROOT + '/history/' + first_id, token=token)['snapshot'] == first
            empty = api('POST', ROOT + '/drafts', status=201, token=token, data={'description': 'E2E disposable draft'})
            empty_path = ROOT + '/drafts/' + empty['id']
            assert api('DELETE', empty_path + f'?expected_revision={empty["draft"]["revision"]}', token=token)['mode'] == 'deleted'
            api('GET', empty_path, token=token, status=404)
            print('PASS history, immutable snapshots, ownership, physical deletion and archive', flush=True)

            page.set_viewport_size({'width': 390, 'height': 844})
            page.goto(base + '/catalog')
            expect(page.get_by_role('heading', name='Каталог СУБД')).to_be_visible()
            expect(page.get_by_role('link', name='Подробнее').first).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 2'), 'Unexpected page overflow on mobile catalog'
            page.get_by_role('link', name='Подробнее').first.click()
            expect(page).to_have_url(re.compile(r'/catalog/[0-9a-f-]+$'))
            page.get_by_role('button', name='Выйти', exact=True).click()
            page.goto(base + '/dashboard')
            expect(page).to_have_url(re.compile(r'/login$'))
            print('PASS mobile catalog, logout and protected route', flush=True)
            if args.admin:
                page.set_viewport_size({'width': 1440, 'height': 900})
                login_ui(page, base, input('Admin email: '), getpass.getpass('Admin password: '))
                page.goto(base + '/admin/values')
                expect(page.get_by_role('heading', name='Администрирование')).to_be_visible()
                expect(page.get_by_role('button', name='Добавить характеристику')).to_be_visible()
                expect(page.locator('.catalog-matrix')).to_be_visible()
                print('PASS admin matrix (read-only)', flush=True)
            assert not errors, f'Unexpected browser exceptions: {len(errors)}'
            print('E2E PASS', flush=True)
        finally:
            browser.close()
            print(f'Test accounts/reports are isolated under prefix e2e-{suffix}; second account e2e-other-{suffix}.', flush=True)


if __name__ == '__main__':
    main()
