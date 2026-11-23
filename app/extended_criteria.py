"""Extended criterion definitions for assisted requirement elicitation.

No DBMS capability values are invented or auto-populated here.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class CriterionSpec:
    code: str
    name: str
    category: str
    description: str
    value_type: str
    direction: str
    unit: str | None
    question: str
    example: str
    evidence_policy: str

NEW_CRITERIA = [
    CriterionSpec('acid_transactions', 'Транзакции ACID', 'integrity', 'Гарантии атомарности, согласованности, изоляции и долговечности транзакций', 'boolean', 'MAX', None, 'Нужно ли выполнять несколько изменений как одну неделимую операцию?', 'Например, списать товар и создать заказ вместе.', 'official_docs'),
    CriterionSpec('unique_constraints', 'Уникальные ограничения', 'integrity', 'Поддержка ограничений уникальности значений', 'boolean', 'MAX', None, 'Нужно ли запрещать повторяющиеся идентификаторы или значения?', 'Например, два аккаунта с одинаковым уникальным номером.', 'official_docs'),
    CriterionSpec('check_constraints', 'Ограничения CHECK', 'integrity', 'Проверка допустимых значений на уровне СУБД', 'boolean', 'MAX', None, 'Нужно ли проверять правила для данных прямо в базе?', 'Например, количество товара не может быть отрицательным.', 'official_docs'),
    CriterionSpec('json_support', 'Работа с JSON', 'data_model', 'Поддержка хранения и запросов к JSON-данным', 'boolean', 'MAX', None, 'Будут ли данные с переменными полями в формате JSON?', 'Например, товары с разными наборами характеристик.', 'official_docs'),
    CriterionSpec('full_text_search', 'Полнотекстовый поиск', 'queries', 'Встроенные механизмы полнотекстового поиска', 'boolean', 'MAX', None, 'Нужен ли поиск по словам внутри текстов?', 'Например, поиск по описаниям товаров.', 'official_docs'),
    CriterionSpec('recursive_queries', 'Рекурсивные запросы', 'queries', 'Поддержка рекурсивных запросов средствами языка запросов', 'boolean', 'MAX', None, 'Нужно ли искать вложенные структуры?', 'Например, дерево подразделений или категорий.', 'official_docs'),
    CriterionSpec('materialized_views', 'Материализованные представления', 'analytics', 'Встроенная поддержка материализованных представлений', 'boolean', 'MAX', None, 'Нужно ли заранее сохранять результаты тяжёлых отчётов?', 'Например, ежедневные агрегаты продаж.', 'official_docs'),
    CriterionSpec('table_partitioning', 'Разделение таблиц на партиции', 'scaling', 'Встроенная поддержка партиционирования таблиц', 'boolean', 'MAX', None, 'Планируется ли разделять очень большие таблицы на части?', 'Например, данные по месяцам.', 'official_docs'),
    CriterionSpec('replication', 'Репликация', 'reliability', 'Наличие поддерживаемых механизмов репликации', 'boolean', 'MAX', None, 'Нужны ли копии базы на других узлах?', 'Например, резервный сервер для чтения или отказоустойчивости.', 'official_docs'),
    CriterionSpec('point_in_time_recovery', 'Восстановление на момент времени', 'reliability', 'Поддержка восстановления базы к выбранному моменту времени при соответствующей конфигурации', 'boolean', 'MAX', None, 'Нужно ли восстановить базу на конкретную минуту до ошибки?', 'Например, восстановить состояние на 10:35.', 'official_docs'),
    CriterionSpec('horizontal_sharding', 'Горизонтальное шардирование', 'scaling', 'Поддерживаемое распределение данных по нескольким узлам; способ зависит от редакции и архитектуры', 'boolean', 'MAX', None, 'Может ли понадобиться распределять данные между несколькими серверами?', 'Например, когда один сервер уже не вмещает всю нагрузку.', 'official_docs'),
    CriterionSpec('managed_service_available', 'Управляемый сервис', 'operations', 'Наличие управляемого предложения для конкретной СУБД у выбранного провайдера', 'boolean', 'MAX', None, 'Хотите ли передать обслуживание базы облачному провайдеру?', 'Например, обновления и резервные копии выполняет сервис.', 'provider_specific'),
    CriterionSpec('tls_support', 'Защищённые соединения TLS', 'security', 'Поддержка шифрования клиентских сетевых соединений', 'boolean', 'MAX', None, 'Нужно ли защищать соединение приложения с базой по сети?', 'Например, при работе через интернет.', 'official_docs'),
    CriterionSpec('geospatial_support', 'Геопространственные запросы', 'queries', 'Поддержка геопространственных типов и операций; расширения учитываются отдельно', 'boolean', 'MAX', None, 'Нужно ли искать объекты по расстоянию или области на карте?', 'Например, ближайшие пункты выдачи.', 'official_docs'),
    CriterionSpec('native_backup_tools', 'Средства резервного копирования', 'reliability', 'Наличие документированных инструментов резервного копирования', 'boolean', 'MAX', None, 'Нужно ли регулярно создавать резервные копии?', 'Например, ежедневное восстановимое сохранение данных.', 'official_docs'),
    CriterionSpec('multi_region_deployment', 'Размещение в нескольких регионах', 'deployment', 'Возможность многорегионального размещения в заданной архитектуре и редакции', 'boolean', 'MAX', None, 'Нужно ли обслуживать пользователей из разных регионов при отказе одного региона?', 'Например, резервная площадка в другом регионе.', 'deployment_specific'),
    CriterionSpec('monthly_total_cost', 'Полная стоимость в месяц', 'economics', 'Оценка совокупной месячной стоимости инфраструктуры, лицензий и сопровождения в одном сценарии', 'numeric', 'MIN', 'RUB/month', 'Какой месячный бюджет на хранение и обслуживание данных?', 'Например, не более 30 000 ₽ в месяц.', 'scenario_estimate'),
    CriterionSpec('p95_query_latency', 'Задержка запросов p95', 'performance', '95-й перцентиль времени ответа на фиксированном воспроизводимом сценарии нагрузки', 'numeric', 'MIN', 'ms', 'Насколько быстро должны отвечать основные запросы?', 'Например, 95% запросов должны выполняться быстрее 200 мс.', 'benchmark_required'),

]

EXISTING_CODES = frozenset({"sql_queries", "document_native", "embedded", "columnar_analytics", "foreign_keys", "storage_cost", "energy_kwh"})
ALL_EXPECTED_CODES = EXISTING_CODES | {x.code for x in NEW_CRITERIA}

# Additional context is deliberately NOT entered into the DBMS scoring table.
CONTEXT_QUESTIONS = [
    {"code": "system_purpose", "question": "Для чего создаётся система?", "example": "Интернет-магазин, документооборот, аналитика"},
    {"code": "data_volume_gb", "question": "Сколько данных планируется хранить?", "example": "Примерно 100 ГБ; можно ответить «не знаю»"},
    {"code": "data_growth", "question": "Как быстро будет расти объём данных?", "example": "Около 10 ГБ в месяц"},
    {"code": "peak_users", "question": "Сколько пользователей работает одновременно в пиковый момент?", "example": "Около 500"},
    {"code": "read_write_ratio", "question": "Чаще читают или изменяют данные?", "example": "90% чтений, 10% изменений"},
    {"code": "availability", "question": "Какой простой допустим?", "example": "До 1 часа в месяц"},
    {"code": "recovery_rpo", "question": "Какой объём последних изменений допустимо потерять при аварии?", "example": "Не более 5 минут"},
    {"code": "recovery_rto", "question": "Как быстро нужно восстановить систему после аварии?", "example": "В течение 30 минут"},
    {"code": "team_expertise", "question": "Кто будет сопровождать базу?", "example": "Один разработчик, отдельного DBA нет"},
    {"code": "deployment_constraints", "question": "Где разрешено размещать данные?", "example": "Только на собственных серверах"},
]

def validate_catalog():
    codes = [x.code for x in NEW_CRITERIA]
    if len(codes) != len(set(codes)) or set(codes) & EXISTING_CODES:
        raise ValueError("Duplicate criterion codes")
    for x in NEW_CRITERIA:
        if x.value_type not in {"numeric", "boolean", "text"} or x.direction not in {"MAX", "MIN", "TARGET"}:
            raise ValueError(f"Invalid type/direction: {x.code}")
        if x.value_type == "numeric" and not x.unit:
            raise ValueError(f"Numeric criterion requires unit: {x.code}")
        if not (x.question and x.example and x.evidence_policy):
            raise ValueError(f"Incomplete guidance: {x.code}")
    return True
