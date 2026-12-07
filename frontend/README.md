# DBMS Choice — frontend

## First run in Docker (from the project root)

Generate the lockfile once; commit it together with package.json:

```bash
docker run --rm -v "$PWD/frontend:/frontend" -w /frontend node:22-bookworm-slim npx --yes npm@11 install --package-lock-only --no-audit --no-fund
docker compose up -d --build frontend
curl -fsS http://localhost:3000/api/health
```

Open http://localhost:3000 and http://localhost:3000/status.
The build runs frontend tests and TypeScript checks automatically. It does not run backend migrations or delete any volumes.

## Local development (Node 22.12+; API running on port 8000)

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173. For checks use `npm test` and `npm run build`.

Requests to `/api/*` are proxied to FastAPI with the prefix removed. No database or GigaChat credentials are required on the client. The application includes authentication, selection workflow, reports, history and catalog administration.

### Authentication (task 2)

Routes: `/login`, `/register`, `/dashboard`, `/profile`, `/admin` (admin only).
Registration creates an analyst; login sends form-encoded credentials; `/auth/me`
validates the session and determines the role. The JWT is retained in sessionStorage
until logout, expiry (401 from the API), or the end of the browser tab session.
The server continues to enforce permissions; the frontend guard is only a UI layer.
The dashboard and administrative pages are implemented in tasks 6 and 7.

## Мастер подбора (задача 4)

После входа откройте `/selection/new`: пять шаблонов загружаются из API, можно создать свой сценарий или продолжить сохранённый черновик. Пять шагов доступны по `/selection/:id?step=1` … `step=5`. URL содержит внешний ID записи, а не внутренний `draft.id`. Значения требований, контекста и политики сохраняются явно. При конфликте версии клиент загружает актуальный черновик и предлагает явно повторить конфликтующее изменение; расчёт и анализ автоматически не повторяются. В ручном режиме пропустите анализ и снимите отметку GigaChat на последнем шаге. Последний сохранённый результат доступен по `/selection/:id/report`; полный отчёт реализован в задаче 5, история снимков — на задаче 6.

## Итоговый отчёт (задача 5)

`/selection/:id/report` отображает сохранённый `last_report`: обзор рейтинга, матрицу соответствия, детализацию весов и вкладов, полноту исходных характеристик и отдельный анализ GigaChat. Места равных кандидатов объединены по `facts.ties`; отсутствующие характеристики не смешиваются с известными отрицательными значениями. Вклады переводятся из долей в баллы только для отображения; рейтинг берётся с сервера. Названия критериев берутся из текущего каталога, при недоступности показываются коды. История неизменяемых снимков и удаление подборов относятся к задаче 6.

### Задача 6. Личный кабинет и история

После сборки API выполните `docker compose exec api alembic upgrade head` (миграция 0003). На странице `/history` доступны черновики, завершённые подборы и отдельные снимки расчётов. Новый расчёт и его снимок сохраняются одной транзакцией. Подбор без истории удаляется физически; подбор с расчётами архивируется, его отчёты остаются в истории. Миграция переносит только доступный `last_report` старых черновиков: ранее перезаписанные отчёты и исторические источники восстановить невозможно. Исторические страницы не запрашивают текущий каталог. Старые `/evaluations` для профилей остаются отдельным совместимым API.

### Каталог и администрирование (задача 7)

- `/catalog`, `/catalog/:id`: каталог активных СУБД, характеристики, источники, даты и полнота данных (авторизация обязательна).
- `/admin`, `/admin/dbms`, `/admin/criteria`, `/admin/values`: управление СУБД, критериями и матрицей характеристик (роль admin).
- СУБД и критерии деактивируются вместо физического удаления. Код, тип, направление и единица существующего критерия защищены от изменения через интерфейс; для новой семантики создаётся новый критерий. Значения можно добавлять, изменять и удалять отдельно. Отсутствие записи не равно false или 0.
- Источники и даты необязательны по действующему API; матрица позволяет выявлять пропуски и значения без источника. Заполнение и научная верификация каталога выполняются отдельно.

## Сквозные проверки (задача 8)

См. `../docs/acceptance.md`. Автоматические браузерные проверки запускаются отдельно от обычной сборки.
