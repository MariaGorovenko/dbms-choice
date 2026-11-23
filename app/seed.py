"""Idempotent starter catalog and template profiles; no invented benchmarks."""
from decimal import Decimal
from sqlalchemy import select
import app.audit  # register transactional audit hooks
from app.database import SessionLocal
from app.models import DBMS, Criterion, SystemProfile, ProfileRequirement

DBMS_DATA = [
    ("PostgreSQL", "relational", "Реляционная объектно-реляционная СУБД", "PostgreSQL License", "https://www.postgresql.org/"),
    ("MySQL", "relational", "Реляционная СУБД", "GPL / commercial", "https://www.mysql.com/"),
    ("MongoDB", "document", "Документно-ориентированная СУБД", "SSPL / commercial", "https://www.mongodb.com/"),
    ("ClickHouse", "columnar_olap", "Колоночная аналитическая СУБД", "Apache 2.0 / commercial offerings", "https://clickhouse.com/"),
    ("SQLite", "embedded_relational", "Встраиваемая реляционная СУБД", "Public domain", "https://www.sqlite.org/"),
]
# Criteria are intentionally capability checks, not subjective performance ratings.
CRITERIA = [
    ("sql_queries", "Поддержка SQL", "data_model", "Наличие SQL как основного языка запросов", "boolean", "MAX"),
    ("document_native", "Документная модель", "data_model", "Нативная документная модель данных", "boolean", "MAX"),
    ("embedded", "Встраиваемое развёртывание", "deployment", "Работа без отдельного серверного процесса", "boolean", "MAX"),
    ("columnar_analytics", "Колоночная аналитическая архитектура", "workload", "Колоночное хранение, ориентированное на аналитику", "boolean", "MAX"),
    ("foreign_keys", "Внешние ключи", "integrity", "Поддержка ограничений внешних ключей", "boolean", "MAX"),
    ("storage_cost", "Стоимость хранения", "economics", "Оценочная стоимость хранения за период; требует измерения", "numeric", "MIN"),
    ("energy_kwh", "Энергопотребление", "ecology", "Измеренная или методически рассчитанная энергия за период", "numeric", "MIN"),
]
# Only categorical capabilities with well-understood meanings; values are starting assumptions for later verification.
CAPABILITIES = {
    "PostgreSQL": {"sql_queries": True, "document_native": False, "embedded": False, "columnar_analytics": False, "foreign_keys": True},
    "MySQL": {"sql_queries": True, "document_native": False, "embedded": False, "columnar_analytics": False, "foreign_keys": True},
    "MongoDB": {"sql_queries": False, "document_native": True, "embedded": False, "columnar_analytics": False, "foreign_keys": False},
    "ClickHouse": {"sql_queries": True, "document_native": False, "embedded": False, "columnar_analytics": True, "foreign_keys": False},
    "SQLite": {"sql_queries": True, "document_native": False, "embedded": True, "columnar_analytics": False, "foreign_keys": True},
}
# Template requirements: 1.0 total weight; examples, not empirical recommendations.
TEMPLATES = [
    ("Корпоративный учёт", "corporate_accounting", "Учёт и целостность связанных данных", [("sql_queries", True, "0.50", True), ("foreign_keys", True, "0.50", True)]),
    ("Интернет-магазин", "e_commerce", "Заказы, каталог и связанные сущности", [("sql_queries", True, "0.50", False), ("foreign_keys", True, "0.50", True)]),
    ("Документооборот", "document_management", "Хранение документов и метаданных", [("document_native", True, "0.50", False), ("sql_queries", True, "0.50", False)]),
    ("Локальная информационная система", "local_system", "Локальное приложение без отдельного сервера", [("embedded", True, "0.70", True), ("sql_queries", True, "0.30", False)]),
    ("Аналитическая система", "analytics", "Аналитика больших наборов данных", [("columnar_analytics", True, "0.70", False), ("sql_queries", True, "0.30", False)]),
]


def seed():
    from app.models import DBMSCriterion
    with SessionLocal() as db:
        # Do not overwrite admin edits; insert only missing records.
        dbms = {x.name: x for x in db.scalars(select(DBMS)).all()}
        criteria = {x.code: x for x in db.scalars(select(Criterion)).all()}
        for name, category, description, license_type, url in DBMS_DATA:
            if name not in dbms:
                item = DBMS(name=name, category=category, description=description, license_type=license_type, official_url=url)
                db.add(item)
                dbms[name] = item
        for code, name, category, description, value_type, direction in CRITERIA:
            if code not in criteria:
                item = Criterion(code=code, name=name, category=category, description=description, value_type=value_type, direction=direction)
                db.add(item)
                criteria[code] = item
        db.flush()
        existing = {(v.dbms_id, v.criterion_id) for v in db.scalars(select(DBMSCriterion)).all()}
        for name, values in CAPABILITIES.items():
            for code, val in values.items():
                pair = (dbms[name].id, criteria[code].id)
                if pair not in existing:
                    db.add(DBMSCriterion(dbms_id=pair[0], criterion_id=pair[1], value_bool=val))
        templates = {(p.scenario_type, p.name): p for p in db.scalars(select(SystemProfile).where(SystemProfile.is_template.is_(True))).all()}
        db.flush()
        for name, scenario, description, reqs in TEMPLATES:
            key = (scenario, name)
            if key not in templates:
                p = SystemProfile(user_id=None, name=name, scenario_type=scenario, description=description, is_template=True)
                db.add(p)
                templates[key] = p
        db.flush()
        existing_req = {(r.profile_id, r.criterion_id) for r in db.scalars(select(ProfileRequirement)).all()}
        for name, scenario, _, reqs in TEMPLATES:
            profile = templates[(scenario, name)]
            for code, val, weight, mandatory in reqs:
                pair = (profile.id, criteria[code].id)
                if pair not in existing_req:
                    db.add(ProfileRequirement(profile_id=pair[0], criterion_id=pair[1], target_bool=val, weight=Decimal(weight), is_mandatory=mandatory))
        db.commit()
        print("Seed complete: 5 DBMS, 7 criteria, 5 templates (existing records preserved)")


if __name__ == "__main__":
    seed()
