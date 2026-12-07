# DBMS Choice — frontend

## First run in Docker (from the project root)

Generate the lockfile once; commit it together with package.json:

```bash
docker run --rm -v "$PWD/frontend:/frontend" -w /frontend node:22-bookworm-slim npm install --package-lock-only --no-audit --no-fund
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

Requests to `/api/*` are proxied to FastAPI with the prefix removed. No database or GigaChat credentials are required on the client. Authentication and the actual selection workflow are intentionally not implemented in task 1.
