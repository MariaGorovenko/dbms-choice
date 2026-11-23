from decimal import Decimal
import pytest
from app.ranking import Candidate, Requirement, rank_dbms


def test_mandatory_excludes_and_ranks():
    requirements = [Requirement('sql', 'boolean', 'MAX', True, Decimal('0.6'), True),
                    Requirement('embedded', 'boolean', 'MAX', True, Decimal('0.4'))]
    result = rank_dbms(requirements, [Candidate('A', {'sql': True, 'embedded': False}),
                                      Candidate('B', {'sql': False, 'embedded': True}),
                                      Candidate('C', {'sql': True, 'embedded': True})])
    assert [r.name for r in result] == ['C', 'A', 'B']
    assert [r.rank for r in result] == [1, 2, None]
    assert result[0].score == 100
    assert result[1].score == 60
    assert result[2].failed_requirements == ['sql']


def test_missing_values_not_optimistically_reweighted():
    requirements = [Requirement('cost', 'numeric', 'MIN', 100, Decimal('0.5')),
                    Requirement('sql', 'boolean', 'MAX', True, Decimal('0.5'), True)]
    result = rank_dbms(requirements, [Candidate('A', {'sql': True}), Candidate('B', {'sql': True, 'cost': 200})])
    assert {r.name: r.score for r in result} == {'A': Decimal('50'), 'B': Decimal('75')}
    assert result[0].name == 'B'
    assert 'cost' in result[1].missing_criteria


def test_numeric_directions_and_zero():
    req = [Requirement('capacity', 'numeric', 'MAX', 100, Decimal('0.5'), True),
           Requirement('cost', 'numeric', 'MIN', 0, Decimal('0.5'))]
    result = rank_dbms(req, [Candidate('A', {'capacity': 120, 'cost': 0}),
                            Candidate('B', {'capacity': 50, 'cost': 10})])
    assert result[0].score == 100
    assert not result[1].eligible


def test_text_target_and_stable_tie():
    req = [Requirement('license', 'text', 'TARGET', 'open', Decimal('1'))]
    result = rank_dbms(req, [Candidate('Z', {'license': ' OPEN '}), Candidate('A', {'license': 'open'})])
    assert [r.name for r in result] == ['A', 'Z']


def test_invalid_requirements():
    with pytest.raises(ValueError):
        rank_dbms([Requirement('x', 'boolean', 'MAX', True, Decimal('0'))], [])
    with pytest.raises(ValueError):
        rank_dbms([Requirement('x', 'numeric', 'MAX', 1, Decimal('1'))], [Candidate('A', {'x': -1})])


def test_missing_mandatory_excludes():
    result = rank_dbms([Requirement('x', 'boolean', 'MAX', True, Decimal('1'), True)], [Candidate('A', {})])
    assert result[0].rank is None
    assert result[0].failed_requirements == ['x']
