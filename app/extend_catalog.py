"""Add missing criteria without touching existing records, templates or ratings.

Usage: python -m app.extend_catalog [--apply]
"""
import argparse
from sqlalchemy import select
from app.models import Criterion
from app.extended_criteria import NEW_CRITERIA, validate_catalog


def extend_catalog(db, *, apply=False):
    validate_catalog()
    existing = {code for code in db.scalars(select(Criterion.code)).all()}
    missing = [spec for spec in NEW_CRITERIA if spec.code not in existing]
    if apply:
        for spec in missing:
            db.add(Criterion(code=spec.code, name=spec.name, category=spec.category,
                             description=spec.description, value_type=spec.value_type,
                             unit=spec.unit, direction=spec.direction, is_active=True))
        db.commit()
    return {"already_present": len(NEW_CRITERIA) - len(missing),
            "missing": len(missing), "inserted": len(missing) if apply else 0,
            "mode": "apply" if apply else "dry-run"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Actually insert missing criteria")
    args = parser.parse_args()
    from app.database import SessionLocal
    with SessionLocal() as db:
        print(extend_catalog(db, apply=args.apply))

if __name__ == "__main__":
    main()
