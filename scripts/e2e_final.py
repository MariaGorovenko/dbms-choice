"""Final browser regression for the verified 5-DBMS catalog (local only).
Creates a dedicated analyst and its own reports; never writes catalog data.
Run the original scripts/e2e.py as well for auth, conflicts and isolation.
"""
import argparse
import json
import re
import secrets
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from e2e import checked, login_ui, ROOT

NAMES = {'PostgreSQL', 'MySQL', 'MongoDB', 'ClickHouse', 'SQLite'}
BASE = {
    'sql_queries': (True, 10, True), 'acid_transactions': (True, 10, True),
    'foreign_keys': (True, 9, True), 'document_native': (True, 4, False),
    'materialized_views': (True, 6, False), 'full_text_search': (True, 7, False),
    'replication': (True, 8, False), 'tls_support': (True, 8, False),
    'native_backup_tools': (True, 8, False),
}
BASE_SCORES = {'PostgreSQL': 94.29, 'MySQL': 91.43, 'SQLite': 62.86}
SHOP = ('Основная база интернет-магазина: заказы, остатки, платежи. SQL, '
        'ACID и внешние ключи обязательны. Желательны документный API, '
        'материализованные представления, полнотекстовый поиск, репликация, TLS и резервное копирование.')


def cases():
    yes = (True, 5, True)
    yield 'shop', SHOP, BASE, BASE_SCORES, 'ranked'
    yield 'mysql', 'SQL и нативный документный API обязательны.', {'sql_queries': yes, 'document_native': yes}, {'MySQL': 100}, 'ranked'
    yield 'mongo', 'Нужна документная СУБД без SQL.', {'document_native': yes, 'sql_queries': (False, 5, True)}, {'MongoDB': 100}, 'ranked'
    yield 'analytics', 'Колоночная аналитическая СУБД с SQL.', {'sql_queries': yes, 'columnar_analytics': yes}, {'ClickHouse': 100}, 'ranked'
    yield 'embedded', 'Локальное приложение со встроенной SQL-базой.', {'sql_queries': yes, 'embedded': yes}, {'SQLite': 100}, 'ranked'
    yield 'tie', 'Интернет-магазин с равными весами всех девяти требований.', {k: (v, 5, m) for k, (v, _, m) in BASE.items()}, {'PostgreSQL': 88.89, 'MySQL': 88.89, 'SQLite': 55.56}, 'ranked'
    yield 'none', 'Одновременно необходимы встраиваемая база и колоночная аналитика.', {'embedded': yes, 'columnar_analytics': yes}, {}, 'ranked'
    yield 'partial', 'SQL обязателен, PITR желательно.', {'sql_queries': yes, 'point_in_time_recovery': (True, 5, False)}, {'PostgreSQL': 100, 'MySQL': 100, 'ClickHouse': 50, 'SQLite': 50}, 'ranked_with_gaps'
    yield 'blocked', 'Необходима оценка неизмеренного энергопотребления.', {'energy_kwh': (100, 5, False)}, None, 'blocked'


def check_facts(facts, policy, expected, status):
    assert facts['status'] == status, facts['status']
    assert {c['name'] for c in facts['candidates']} == NAMES
    assert len(facts['candidates']) == len(NAMES)
    assert {r['code'] for r in facts['requirements']} == set(policy)
    actual = {c['name']: c for c in facts['candidates']}
    assert {n for n, c in actual.items() if c['eligible']} == set(expected)
    for n, c in actual.items():
        assert abs(Decimal(c['score']) - Decimal(str(expected.get(n, 0)))) <= Decimal('0.0051'), (n, c['score'])
        assert set(c['details']) == set(policy)
        if not c['eligible']:
            assert c['failed_requirements'], n
        else:
            assert not c['failed_requirements'], n
    for r in facts['requirements']:
        v, _, m = policy[r['code']]
        assert r['target'].lower() == str(v).lower() and r['mandatory'] == m
    assert not facts['context_used_for_scoring']
    if status == 'ranked_with_gaps':
        assert facts['coverage']['point_in_time_recovery']['missing'] == 2
        assert 'point_in_time_recovery' in actual['ClickHouse']['missing_criteria']
    return actual


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base', default='http://localhost:3000')
    p.add_argument('--headed', action='store_true')
    p.add_argument('--with-llm', action='store_true', help='Require a successful real GigaChat extraction AND interpretation')
    p.add_argument('--output', type=Path, required=True, help='New directory for JSON and screenshots; use a directory outside the repository')
    args = p.parse_args()
    base = args.base.rstrip('/')
    assert urlsplit(base).hostname in ('localhost', '127.0.0.1', '::1'), 'Local only'
    args.output.mkdir(parents=True, exist_ok=False)
    suffix = secrets.token_hex(5)
    email, password = f'final-e2e-{suffix}@example.com', secrets.token_urlsafe(24)
    outcome = {'status': 'running', 'test_account': email, 'llm_requested': args.with_llm, 'cases': []}
    def save():
        (args.output/'report.json').write_text(json.dumps(outcome, ensure_ascii=False, indent=2), encoding='utf-8')
    save()
    expect.set_options(timeout=20_000)
    current = 'setup'
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not args.headed)
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        page = ctx.new_page()
        page.set_default_timeout(20_000)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        token = None
        def api(method, path, status=200, **kw):
            h = {'Authorization': f'Bearer {token}'} if token else {}
            return checked(ctx.request.fetch(base+'/api'+path, method=method, headers=h, **kw), status)
        try:
            assert api('GET', '/health') == {'status':'ok', 'database':'ok', 'redis':'ok'}
            api('POST','/auth/register',201,data={'email':email,'password':password,'full_name':'Final E2E '+suffix})
            login_ui(page, base, email, password)
            token = page.evaluate("sessionStorage.getItem('dbms-choice.access-token')")
            assert token
            catalog = {c['code']:c for c in api('GET',ROOT+'/catalog')['criteria']}
            specs = list(cases())
            if args.with_llm:
                specs.append(('shop_live_llm', SHOP, BASE, BASE_SCORES, 'ranked'))
            baseline_facts = None
            for current, description, policy, expected, status in specs:
                live = current == 'shop_live_llm'
                page.goto(base+'/selection/new')
                page.get_by_label('Название подбора').fill('Final E2E '+current+' '+suffix)
                page.get_by_label('Назначение, данные, нагрузка и ограничения').fill(description)
                page.get_by_role('button',name='Создать черновик и продолжить').click()
                expect(page).to_have_url(re.compile(r'/selection/[0-9a-f-]+\?step=2$'))
                did = urlsplit(page.url).path.split('/')[-1]
                path = ROOT+'/drafts/'+did
                inferred = []
                if live:
                    with page.expect_response(lambda r: r.url.endswith(path+'/analyze') and r.request.method=='POST', timeout=310_000) as event:
                        page.get_by_role('button',name='Анализировать описание с GigaChat').click()
                    draft = checked(event.value)['draft']
                    inferred = sorted(k for k,v in draft['answers'].items() if v['status']=='inferred' and v['source']=='llm')
                    assert inferred, 'Real GigaChat returned no inferred requirements'
                    assert not any(v['status']=='confirmed' for v in draft['answers'].values())
                page.get_by_role('button',name='К требованиям (можно без ИИ)').click(timeout=310_000 if live else 20_000)
                for code,(value,weight,mandatory) in policy.items():
                    label = catalog[code]['name']
                    editor = page.locator('article.requirement-row').filter(has=page.get_by_label(label,exact=True))
                    control = editor.get_by_label(label,exact=True)
                    if type(value) is bool:
                        control.select_option(str(value).lower())
                    else:
                        control.fill(str(value))
                    editor.get_by_role('button',name='Подтвердить',exact=True).click()
                    expect(editor.get_by_text('Подтверждено',exact=True)).to_be_visible()
                page.get_by_role('button',name='Продолжить',exact=True).click()
                for code,(_,weight,mandatory) in policy.items():
                    row = page.locator('.policy-row').filter(has=page.get_by_text(catalog[code]['name'],exact=True))
                    slider = row.get_by_role('slider')
                    slider.focus()
                    start = int(slider.get_attribute('aria-valuenow'))
                    key = 'ArrowRight' if weight > start else 'ArrowLeft'
                    for _ in range(abs(weight-start)): slider.press(key)
                    expect(slider).to_have_attribute('aria-valuenow',str(weight))
                    cb = row.get_by_role('checkbox',name='Обязательный критерий')
                    cb.set_checked(mandatory)
                page.get_by_role('button',name='Сохранить приоритеты и продолжить').click()
                # The UI can finish asynchronously; wait for step 5 before reading saved state.
                expect(page.get_by_text('Проверка готовности расчёта',exact=True)).to_be_visible()
                draft = api('GET',path)
                assert {k:(v['weight'],v['mandatory']) for k,v in draft['decision_policy'].items()} == {k:(w,m) for k,(_,w,m) in policy.items()}
                readiness = api('GET',path+'/readiness')
                button = page.get_by_role('button',name='Рассчитать рейтинг')
                if expected is None:
                    expect(page.get_by_text('Расчёт заблокирован',exact=True)).to_be_visible()
                    expect(button).to_be_disabled()
                    assert not readiness['ready']
                    api('POST',path+'/run',422,data={'expected_revision':draft['revision'],'with_llm':False})
                    assert not api('GET',ROOT+'/history?draft_id='+did)
                    page.screenshot(path=str(args.output/(current+'.png')))
                    outcome['cases'].append({'id':current,'status':'PASS','blocked':True,'blockers':readiness['blockers']})
                else:
                    expect(button).to_be_enabled()
                    assert readiness['ready']
                    page.get_by_role('checkbox',name='Дополнить математический рейтинг анализом GigaChat').set_checked(live)
                    button.click()
                    expect(page).to_have_url(re.compile(r'/report$'),timeout=310_000 if live else 20_000)
                    report = api('GET',path)['last_report']
                    facts = report['facts']
                    actual = check_facts(facts,policy,expected,status)
                    if current == 'shop': baseline_facts = facts
                    if live:
                        assert report['commentary_status']=='generated' and report['commentary'], 'Real interpretation unavailable'
                        assert facts == baseline_facts, 'LLM changed deterministic facts'
                    else:
                        assert report['commentary_status']=='not_requested'
                    table = page.locator('table.report-table').first
                    for n,c in actual.items():
                        row = table.get_by_role('row').filter(has=page.get_by_role('rowheader',name=n,exact=True))
                        expect(row.get_by_text('Допущена' if c['eligible'] else 'Исключена',exact=True)).to_be_visible()
                        shown = row.get_by_role('cell').nth(1).inner_text().replace(',','.').replace('\u00a0','').replace('\u202f','')
                        assert abs(Decimal(shown)-Decimal(c['score'])) <= Decimal('0.000051'), (n,shown,c['score'])
                    if not expected:
                        expect(page.get_by_text('Нет допустимых кандидатов',exact=True)).to_be_visible()
                    else:
                        winners = {n for n,s in expected.items() if s==max(expected.values())}
                        leader = page.locator('.report-leader')
                        for n in winners: expect(leader.get_by_text(n,exact=False).first).to_be_visible()
                        if len(winners)>1:
                            expect(leader.get_by_text('Равнозначные лидеры формального рейтинга',exact=True)).to_be_visible()
                    page.screenshot(path=str(args.output/(current+'.png')),full_page=True)
                    for tab in ('Сравнение','Расчёт','Данные','ИИ-анализ'):
                        page.get_by_role('tab',name=tab,exact=True).click()
                        expect(page.get_by_role('tabpanel')).to_be_visible()
                        if tab=='Данные' and status=='ranked_with_gaps':
                            expect(page.get_by_role('tabpanel').get_by_text('Нет данных',exact=True).first).to_be_visible()
                        if tab=='ИИ-анализ' and live:
                            expect(page.get_by_text('Контекстная рекомендация',exact=True)).to_be_visible()
                    hist = api('GET',ROOT+'/history?draft_id='+did)
                    assert len(hist)==1
                    snap = api('GET',ROOT+'/history/'+hist[0]['id'])['snapshot']
                    assert snap['report']==report
                    page.reload()
                    expect(page.get_by_text('Математический рейтинг',exact=True)).to_be_visible()
                    outcome['cases'].append({'id':current,'status':'PASS','draft_id':did,'history_id':hist[0]['id'], 'facts':facts,'commentary_status':report['commentary_status'],'inferred_codes':inferred})
                assert not errors, f'Unexpected JS errors: {errors}'
                save(); print('PASS',current,flush=True)
            outcome['status']='PASS'; save(); print('FINAL E2E PASS',flush=True)
        except Exception as exc:
            outcome['status']='FAIL'; outcome['failed_case']=current; outcome['error']=str(exc); save()
            try: page.screenshot(path=str(args.output/'failure.png'),full_page=True)
            except Exception: pass
            raise
        finally:
            browser.close()
            print('Report:',args.output/'report.json',flush=True)


if __name__=='__main__':
    main()
