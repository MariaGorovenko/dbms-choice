"""Read existing SQLAlchemy tables and invoke the pure ranking engine."""
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import DBMS, Criterion, DBMSCriterion, ProfileRequirement
from app.ranking import Candidate, Requirement, rank_dbms


def rank_profile(db: Session, profile_id):
    rows = db.execute(
        select(ProfileRequirement, Criterion)
        .join(Criterion, Criterion.id == ProfileRequirement.criterion_id)
        .where(ProfileRequirement.profile_id == profile_id)
        .order_by(Criterion.code)
    ).all()
    if not rows:
        raise ValueError('Profile has no requirements')
    requirements = []
    for requirement, criterion in rows:
        if not criterion.is_active:
            raise ValueError(f'Inactive criterion in profile: {criterion.code}')
        target = getattr(requirement, f'target_{"numeric" if criterion.value_type == "numeric" else "bool" if criterion.value_type == "boolean" else "text"}')
        requirements.append(Requirement(criterion.code, criterion.value_type,
                                        criterion.direction, target, requirement.weight,
                                        requirement.is_mandatory))
    dbms_rows = db.scalars(select(DBMS).where(DBMS.is_active.is_(True)).order_by(DBMS.name)).all()
    values = db.execute(
        select(DBMSCriterion, Criterion)
        .join(Criterion, Criterion.id == DBMSCriterion.criterion_id)
        .where(Criterion.is_active.is_(True))
    ).all()
    by_dbms = {item.id: {} for item in dbms_rows}
    for item, criterion in values:
        if item.dbms_id in by_dbms:
            field = 'value_numeric' if criterion.value_type == 'numeric' else 'value_bool' if criterion.value_type == 'boolean' else 'value_text'
            by_dbms[item.dbms_id][criterion.code] = getattr(item, field)
    candidates = [Candidate(item.name, by_dbms[item.id], str(item.id)) for item in dbms_rows]
    return rank_dbms(requirements, candidates)
