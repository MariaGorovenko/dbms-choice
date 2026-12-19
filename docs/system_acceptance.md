# Итоговая приемка DBMS Choice

Тестовый патч не меняет код приложения, контейнеры, БД или миграции.
Все проверки выполняются на локальной установке. Каталог СУБД не редактируется.
E2E создают новые тестовые учетные записи, собственные подборы, ручные источники
и безопасные демонстрационные файлы; эти объекты остаются в БД как доказательства.
Не запускайте приемку параллельно с редактированием каталога или другой приемкой.
Перед запуском необходимо завершить текущие операции резервирования.
Никаких `down -v`, `FLUSHALL`, восстановления поверх рабочей БД или удаления томов.

## 1. Подготовка и базовые тесты

Из корня проекта, терминал macOS (zsh):

```sh
set -o pipefail
RUN_DIR="$HOME/dbms-choice-experiments/acceptance-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$RUN_DIR"
git rev-parse HEAD | tee "$RUN_DIR/revision.txt"
git status --short | tee "$RUN_DIR/git-status.txt"
docker compose ps | tee "$RUN_DIR/compose-ps.txt"
docker compose exec -T api alembic current | tee "$RUN_DIR/alembic-current.txt"
docker compose exec -T api alembic heads | tee "$RUN_DIR/alembic-heads.txt"
curl --fail --silent --show-error http://localhost:8000/health | tee "$RUN_DIR/health.json"
docker compose exec -T api pytest -q | tee "$RUN_DIR/pytest-before.log"
docker build --progress=plain --target build -t dbms-choice-frontend-acceptance:local frontend
docker run --rm --network none dbms-choice-frontend-acceptance:local npm test | tee "$RUN_DIR/vitest.log"
docker run --rm --network none dbms-choice-frontend-acceptance:local npm run build | tee "$RUN_DIR/frontend-build.log"
```

Проверить статус всех шести сервисов; `db` и `redis` должны быть healthy.
Ожидаемые миграции - `0005_backup_operations (head)` (сверить current и heads).
В журналах lifecycle/backup должны быть отметки запуска worker.
Для Nginx-фронтенда npm недоступна, поэтому используется локальный образ стадии build.
Если любой шаг завершился ошибкой, дальнейшие этапы не запускать до исправления.

## 2. Браузерные тесты (по очереди)

Установленное окружение `.venv-e2e`; при live GigaChat отключить VPN.
Административные сценарии запрашивают существующий логин и пароль локально;
не копировать их в отчеты. Не запускать несколько команд одновременно.

```sh
source .venv-e2e/bin/activate

python scripts/e2e.py --admin 2>&1 | tee "$RUN_DIR/e2e-regression.log"
python scripts/e2e_final.py --with-llm --output "$RUN_DIR/selection" 2>&1 | tee "$RUN_DIR/e2e-selection.log"
python scripts/e2e_ecology.py --output "$RUN_DIR/ecology" 2>&1 | tee "$RUN_DIR/e2e-ecology.log"
python scripts/e2e_system.py --outage-and-restart --output "$RUN_DIR/system" 2>&1 | tee "$RUN_DIR/e2e-system.log"
python scripts/e2e_backup.py --output "$RUN_DIR/backup" 2>&1 | tee "$RUN_DIR/e2e-backup.log"
```

Браузер по умолчанию headless; при диагностике добавить `--headed`.
Использовать новый подкаталог при каждом повторном запуске. Если один сценарий
не прошел, остановиться и диагностировать ошибку; предыдущие успешные отчеты
не перезаписывать. Интегрированный сценарий:

- проверяет страницу автора, регистрацию, доступы и исходный рейтинг;
- меняет роль только нового тестового пользователя и сразу возвращает analyst;
- создает, редактирует и удаляет запись метаданных через UI, сравнивает журнал;
- сканирует семь файлов нового демо-источника, сравнивает реальные SHA-256,
  фильтрует по имени, объему и доступным датам обращения;
- фиксирует экологическую оценку, проверяет запрет неподтвержденного удаления;
- удаляет один специально предусмотренный демо-файл через UI, подтверждает
  факт на диске, защищенность backup.sql; меняет политику и ждет именно
  периодический worker (до 180 секунд), сравнивает хеши архивированных файлов;
- повторяет сканирование и оценку, сравнивает исходные исторические отчеты;
- ищет записи аудита, подтверждает наличие ключа Redis и положительного TTL;
- временно останавливает **только Redis**, проверяет health 503 и чтение
  справочника/расчет рейтинга из PostgreSQL, запускает Redis в finally;
- перезапускает API, frontend и lifecycle, проверяет сохранность записей;
- снова выполняет тот же математический подбор, сравнивает баллы и каталог.

Без флага `--outage-and-restart` последние отказоустойчивые проверки имеют
статус NOT_RUN. При ошибке очистки роли вручную понизить только новый тестовый
аккаунт из report.json; фактического администратора не изменять.
Если тест прервался на остановке Redis, выполнить `docker compose start redis`.

Резервирование проверяется независимым `e2e_backup.py` уже после создания
тестовых данных. Он создает реальную полную и инкрементальную копию,
проверяет целостность, выявляет изменение временной копии манифеста и
восстанавливает обе копии в изолированных экземплярах. Дополнительно сверяет чтение метаданных pgBackRest с правильным и неверным ключом (не меняя конфигурацию или реальный ключ). Не повреждает рабочую копию.

## 3. Количественный эксперимент

```sh
EXP="course-acceptance-$(date +%Y%m%d-%H%M%S)"
docker compose exec -T api python -m app.course_experiment --source db --llm live --output "/tmp/$EXP"
docker compose cp "api:/tmp/$EXP" "$RUN_DIR/"
docker compose exec -T api pytest -q | tee "$RUN_DIR/pytest-after.log"
curl --fail --silent --show-error http://localhost:8000/health | tee "$RUN_DIR/health-after.json"
```

Сверить 118 сценариев, матрицу 89/125, исходные баллы и результаты сетки весов с
прошлым экспериментом. Live GigaChat может сформулировать другие валидные
предложения; оценивать фактическое извлечение и неизменность facts,
а не совпадение текста. Не заявлять PASS, если у внешнего провайдера отказ.

## 4. Приемка отчетов

Ожидаемые маркеры: E2E PASS, FINAL E2E PASS, ECOLOGY E2E PASS, SYSTEM E2E PASS,
BACKUP E2E PASS. Для каждого JSON использовать реальные status/checks/cases.
Отдельно сверить фактическое число тестов, сообщения об ошибках и предупреждения,
длительность, успешное восстановление, совпадение контрольных данных,
наличие новых скриншотов. Не включать .env, резервные копии, ключи, пароли,
содержимое рабочих томов или историю терминала с секретами в отправляемый архив.
Все отчеты проверить на случайно появившиеся секреты перед передачей.
Не считать полный перечень функций подтвержденным, пока все этапы не завершены.
