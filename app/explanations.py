"""Explain the deterministic ranking results without changing their scores.

This module intentionally does not call an LLM: every statement is derived from
rank_dbms details and can be reproduced. Scores are not performance benchmarks.
"""
from decimal import Decimal
from typing import Any
from app.ranking import RankedCandidate


def _pct(value: Any) -> float:
    return round(float(Decimal(str(value)) * 100), 2)


def explain_candidate(result: RankedCandidate) -> dict:
    """Return a JSON-serializable explanation of a ranked candidate."""
    criteria = []
    for code, detail in sorted(result.details.items()):
        actual = detail['actual']
        missing = actual is None
        matched = bool(detail['matched'])
        mandatory = bool(detail['mandatory'])
        if missing:
            reason = 'Нет данных о характеристике СУБД'
        elif matched:
            reason = 'Требование выполнено'
        else:
            reason = 'Требование не выполнено'
        criteria.append({
            'criterion': code,
            'target': detail['target'],
            'actual': actual,
            'mandatory': mandatory,
            'matched': matched,
            'missing': missing,
            'normalized_score': _pct(detail['normalized_score']),
            'contribution_points': _pct(detail['weighted_contribution']),
            'reason': reason,
        })
    failed = [item for item in criteria if item['mandatory'] and not item['matched']]
    matched = [item for item in criteria if item['matched']]
    unmet_optional = [item for item in criteria if not item['mandatory'] and not item['matched']]
    if not result.eligible:
        names = ', '.join(item['criterion'] for item in failed)
        summary = f'{result.name} исключена из рейтинга: не выполнены обязательные требования ({names}).'
    else:
        summary = (f'{result.name}: место {result.rank}, оценка {_pct(result.score / 100):g} из 100. '
                   f'Выполнено требований: {len(matched)} из {len(criteria)}.')
    return {
        'dbms': result.name,
        'dbms_id': result.identifier,
        'rank': result.rank,
        'eligible': result.eligible,
        'score': round(float(result.score), 2),
        'summary': summary,
        'criteria': criteria,
        'failed_mandatory': [item['criterion'] for item in failed],
        'unmet_optional': [item['criterion'] for item in unmet_optional],
        'missing_criteria': list(result.missing_criteria),
        'note': ('Баллы отражают соответствие введённым требованиям и весам, '
                 'а не измеренную производительность СУБД.'),
    }


def explain_ranking(results: list[RankedCandidate]) -> dict:
    """Explain a complete ranking, including excluded candidates and ties."""
    explained = [explain_candidate(item) for item in results]
    eligible = [item for item in explained if item['eligible']]
    top_score = max((item['score'] for item in eligible), default=None)
    leaders = [item['dbms'] for item in eligible if item['score'] == top_score]
    if not eligible:
        overview = 'Ни одна СУБД не удовлетворяет всем обязательным требованиям.'
    elif len(leaders) > 1:
        overview = ('Лидеры с одинаковой оценкой: ' + ', '.join(leaders) + '. '
                    'Текущих критериев недостаточно для выбора единственного лидера.')
    else:
        overview = f'Лидер по введённым требованиям: {leaders[0]}.'
    return {'overview': overview, 'eligible_count': len(eligible),
            'excluded_count': len(explained) - len(eligible),
            'leaders': leaders, 'results': explained}
