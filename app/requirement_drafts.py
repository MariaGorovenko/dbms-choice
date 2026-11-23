"""Deterministic draft model. LLM suggestions are never automatically confirmed."""
from __future__ import annotations
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

STATUSES = frozenset({'unknown', 'inferred', 'confirmed', 'not_applicable'})
SOURCES = frozenset({'user', 'llm', 'template'})
MAX_TEXT = 12000


def new_draft(profile_id: str | None = None, description: str = '', *, now=None) -> dict:
    if not isinstance(description, str) or len(description) > MAX_TEXT:
        raise ValueError('description must be a string of at most 12000 characters')
    return {'id': str(uuid4()), 'profile_id': profile_id, 'description': description,
            'context': {}, 'answers': {}, 'questions': [], 'revision': 0,
            'created_at': (now or datetime.now(timezone.utc)).isoformat()}


def set_context(draft: dict, key: str, value: Any, *, source: str = 'user') -> dict:
    if not isinstance(key, str) or not key or len(key) > 100 or key.startswith('_'):
        raise ValueError('invalid context key')
    if source not in SOURCES or not isinstance(value, (str, bool, int, float, type(None))):
        raise ValueError('invalid context value or source')
    if isinstance(value, str) and len(value) > 2000:
        raise ValueError('context value too long')
    result = deepcopy(draft)
    result['context'][key] = {'value': value, 'source': source}
    result['revision'] += 1
    return result


def set_answer(draft: dict, code: str, *, status: str, value: Any = None,
               source: str = 'user', evidence: str = '',
               allowed_codes: set[str] | None = None) -> dict:
    if not isinstance(code, str) or not code or len(code) > 100:
        raise ValueError('invalid criterion code')
    if allowed_codes is not None and code not in allowed_codes:
        raise ValueError('criterion not in catalog')
    if status not in STATUSES or source not in SOURCES:
        raise ValueError('invalid status or source')
    if status in {'unknown', 'not_applicable'} and value is not None:
        raise ValueError('unknown/N/A must not have a value')
    if status in {'inferred', 'confirmed'} and (value is None or type(value) not in (str, bool, int, float)):
        raise ValueError('answer must be scalar and non-null')
    if isinstance(value, str) and (not value.strip() or len(value) > 500):
        raise ValueError('invalid text value')
    if not isinstance(evidence, str) or len(evidence) > 2000:
        raise ValueError('invalid evidence')
    if status == 'confirmed' and source == 'llm':
        raise ValueError('LLM cannot confirm answers')
    result = deepcopy(draft)
    result['answers'][code] = {'status': status, 'value': value, 'source': source,
                               'evidence': evidence}
    result['revision'] += 1
    return result


def confirm_answer(draft: dict, code: str, *, value: Any = None) -> dict:
    old = draft['answers'].get(code)
    if old is None or old['status'] not in {'inferred', 'confirmed'}:
        raise ValueError('no proposed value to confirm')
    selected = old['value'] if value is None else value
    return set_answer(draft, code, status='confirmed', value=selected,
                      source='user', evidence=old.get('evidence', ''))


def add_question(draft: dict, code: str | None, question: str, *,
                 allowed_codes: set[str] | None = None) -> dict:
    if code is not None and allowed_codes is not None and code not in allowed_codes:
        raise ValueError('unknown criterion')
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 1000:
        raise ValueError('invalid question')
    result = deepcopy(draft)
    if not any(q['code'] == code and q['text'] == question for q in result['questions']):
        result['questions'].append({'code': code, 'text': question})
        result['revision'] += 1
    return result


def readiness(draft: dict, required_codes: set[str]) -> dict:
    """Readiness for review, not automatic permission to run ranking."""
    missing = sorted(code for code in required_codes if draft['answers'].get(code, {}).get('status') != 'confirmed')
    return {'ready_for_review': not missing, 'unconfirmed_codes': missing}


def confirmed_values(draft: dict, catalog_types: dict[str, str]) -> dict:
    """Only confirmed values with exact type checks; no automatic profile writes."""
    output = {}
    for code, answer in draft['answers'].items():
        if answer['status'] != 'confirmed':
            continue
        kind = catalog_types.get(code)
        value = answer['value']
        valid = ((kind == 'boolean' and type(value) is bool) or
                 (kind == 'numeric' and type(value) in (int, float)) or
                 (kind == 'text' and type(value) is str))
        if not valid:
            raise ValueError(f'type mismatch for {code}')
        output[code] = value
    return output
