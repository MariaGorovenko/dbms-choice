from decimal import Decimal
from app.ranking import Candidate, Requirement, rank_dbms
from app.explanations import explain_candidate, explain_ranking


def req(code, mandatory=False):
    return Requirement(code, 'boolean', 'MAX', True, Decimal('1'), mandatory)


def test_excluded_and_missing_mandatory():
    result = rank_dbms([req('sql', True)], [Candidate('A', {})])[0]
    item = explain_candidate(result)
    assert not item['eligible']
    assert item['failed_mandatory'] == ['sql']
    assert item['missing_criteria'] == ['sql']
    assert item['criteria'][0]['reason'] == 'Нет данных о характеристике СУБД'


def test_weighted_contribution():
    requirements = [Requirement('a', 'boolean', 'MAX', True, Decimal('0.75')),
                    Requirement('b', 'boolean', 'MAX', True, Decimal('0.25'))]
    result = rank_dbms(requirements, [Candidate('A', {'a': True, 'b': False})])[0]
    item = explain_candidate(result)
    assert item['score'] == 75
    assert sum(c['contribution_points'] for c in item['criteria']) == 75
    assert item['unmet_optional'] == ['b']


def test_tied_leaders_reported():
    results = rank_dbms([req('sql', True)], [Candidate('MySQL', {'sql': True}), Candidate('PostgreSQL', {'sql': True})])
    report = explain_ranking(results)
    assert report['eligible_count'] == 2
    assert report['leaders'] == ['MySQL', 'PostgreSQL']
    assert 'одинаковой' in report['overview']


def test_no_eligible_candidates():
    results = rank_dbms([req('sql', True)], [Candidate('X', {'sql': False})])
    report = explain_ranking(results)
    assert report['leaders'] == []
    assert report['excluded_count'] == 1


def test_explanations_do_not_change_scores():
    results = rank_dbms([req('sql')], [Candidate('A', {'sql': True})])
    before = [(r.score, r.rank, r.eligible) for r in results]
    explain_ranking(results)
    assert before == [(r.score, r.rank, r.eligible) for r in results]
