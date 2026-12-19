"""Dedicated Compose worker. A failure in one source does not stop the loop."""
import logging
import time

from sqlalchemy import select

from app.database import SessionLocal
from app.models import DataSource, RetentionPolicy
from app.retention import apply_archives, demo_source, lock_source

logger = logging.getLogger(__name__)
INTERVAL_SECONDS = 60


def run_once():
    with SessionLocal() as db:
        ids = db.scalars(select(DataSource.id).join(RetentionPolicy, RetentionPolicy.source_id == DataSource.id)
                         .where(DataSource.is_active.is_(True), DataSource.source_type == "filesystem",
                                RetentionPolicy.is_active.is_(True), RetentionPolicy.action == "ARCHIVE")
                         .distinct()).all()
    for source_id in ids:
        try:
            with SessionLocal() as db:
                source = lock_source(db, source_id)
                if source is not None and demo_source(source):
                    result = apply_archives(db, source)
                    db.commit()
                    if result["archived"] or result["errors"]:
                        logger.info("Retention source %s: %s", source_id, result)
        except Exception:
            logger.exception("Retention failed for source %s", source_id)


def main():
    logging.basicConfig(level=logging.INFO)
    logger.info("Retention worker started, interval %s seconds", INTERVAL_SECONDS)
    while True:
        try:
            run_once()
        except Exception:
            logger.exception("Retention cycle failed; will retry")
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
