"""Deterministic multicriteria DBMS ranking; no database writes or HTTP routes.

Numeric target semantics: MAX = minimum desired value, MIN = maximum allowed
value, TARGET = exact preferred value. Numeric units must be comparable.
"""
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any


@dataclass(frozen=True)
class Requirement:
    code: str
    value_type: str
    direction: str
    target: Any
    weight: Decimal
    mandatory: bool = False


@dataclass(frozen=True)
class Candidate:
    name: str
    values: dict[str, Any]
    identifier: str | None = None


@dataclass
class RankedCandidate:
    name: str
    identifier: str | None
    eligible: bool
    score: Decimal
    rank: int | None = None
    failed_requirements: list[str] = field(default_factory=list)
    missing_criteria: list[str] = field(default_factory=list)
    details: dict[str, dict] = field(default_factory=dict)


def number(value: Any) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError('Numeric value required')
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError('Invalid numeric value') from exc
    if not result.is_finite():
        raise ValueError('Numeric values must be finite')
    return result


def validate_requirements(requirements: list[Requirement]) -> None:
    if not requirements:
        raise ValueError('At least one requirement is required')
    seen = set()
    for req in requirements:
        if not req.code or req.code in seen:
            raise ValueError('Criterion codes must be unique and nonempty')
        seen.add(req.code)
        if req.value_type not in ('numeric', 'boolean', 'text'):
            raise ValueError(f'Unsupported type for {req.code}')
        if req.direction not in ('MAX', 'MIN', 'TARGET'):
            raise ValueError(f'Unsupported direction for {req.code}')
        if req.value_type != 'numeric' and req.direction not in ('MAX', 'TARGET'):
            raise ValueError(f'Non-numeric criterion {req.code} cannot use MIN')
        weight = number(req.weight)
        if not 0 <= weight <= 1:
            raise ValueError(f'Weight outside [0,1]: {req.code}')
        if req.value_type == 'numeric':
            number(req.target)
        elif req.value_type == 'boolean':
            if type(req.target) is not bool:
                raise ValueError(f'Boolean target required: {req.code}')
        elif not isinstance(req.target, str) or not req.target.strip():
            raise ValueError(f'Nonempty text target required: {req.code}')
    if sum((number(r.weight) for r in requirements), Decimal(0)) <= 0:
        raise ValueError('Sum of weights must be positive')


def evaluate_value(req: Requirement, actual: Any) -> tuple[bool, Decimal]:
    """Return (meets target, score in [0,1]). Missing values handled by caller."""
    if req.value_type == 'boolean':
        if type(actual) is not bool:
            raise ValueError('Boolean actual required')
        matched = actual is req.target
        return matched, Decimal(int(matched))
    if req.value_type == 'text':
        if not isinstance(actual, str):
            raise ValueError('Text actual required')
        matched = actual.strip().casefold() == req.target.strip().casefold()
        return matched, Decimal(int(matched))
    actual_num, target_num = number(actual), number(req.target)
    if req.direction == 'MAX':
        meets = actual_num >= target_num
    elif req.direction == 'MIN':
        meets = actual_num <= target_num
    else:
        meets = actual_num == target_num
    # Relative scoring is meaningful only for nonnegative quantities.
    if actual_num < 0 or target_num < 0:
        raise ValueError(f'Negative numeric quantities are unsupported: {req.code}')
    if req.direction == 'MAX':
        score = Decimal(1) if target_num == 0 else min(Decimal(1), actual_num / target_num)
    elif req.direction == 'MIN':
        score = Decimal(1) if actual_num <= target_num else (target_num / actual_num if actual_num else Decimal(1))
    else:
        scale = max(abs(actual_num), abs(target_num))
        score = Decimal(1) if scale == 0 else max(Decimal(0), Decimal(1) - abs(actual_num - target_num) / scale)
    return meets, score


def rank_dbms(requirements: list[Requirement], candidates: list[Candidate]) -> list[RankedCandidate]:
    """Rank eligible candidates; excluded candidates follow with rank=None.

    Missing optional criterion scores zero, without reweighting. Missing mandatory
    criterion excludes the candidate. Invalid present values are rejected.
    """
    validate_requirements(requirements)
    if len({c.identifier or c.name for c in candidates}) != len(candidates):
        raise ValueError('Duplicate candidate identifiers')
    total_weight = sum((number(r.weight) for r in requirements), Decimal(0))
    results = []
    for candidate in candidates:
        result = RankedCandidate(name=candidate.name, identifier=candidate.identifier,
                                 eligible=True, score=Decimal(0))
        weighted = Decimal(0)
        for req in requirements:
            value = candidate.values.get(req.code)
            if value is None:
                meets, partial = False, Decimal(0)
                result.missing_criteria.append(req.code)
            else:
                meets, partial = evaluate_value(req, value)
            if req.mandatory and not meets:
                result.eligible = False
                result.failed_requirements.append(req.code)
            contribution = number(req.weight) * partial / total_weight
            weighted += contribution
            result.details[req.code] = {
                'target': str(req.target), 'actual': None if value is None else str(value),
                'matched': meets, 'mandatory': req.mandatory,
                'normalized_score': str(partial), 'weighted_contribution': str(contribution),
            }
        result.score = weighted * Decimal(100) if result.eligible else Decimal(0)
        results.append(result)
    results.sort(key=lambda r: (not r.eligible, -r.score if r.eligible else Decimal(0), r.name.casefold()))
    rank = 0
    for result in results:
        if result.eligible:
            rank += 1
            result.rank = rank
    return results
